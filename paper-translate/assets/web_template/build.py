#!/usr/bin/env python3
"""Add a synchronized PDF view to an existing paper translation."""

import argparse
import base64
from collections import Counter
from html import escape
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from bs4 import BeautifulSoup
import pymupdf as fitz

if __package__:
    from .positions import position_blocks
else:
    from positions import position_blocks

ROOT = Path(__file__).resolve().parent
# Shared delimiters allow older and newer builders to update the same HTML.
BEGIN = "<!-- LATO parallel reader: begin -->"
END = "<!-- LATO parallel reader: end -->"
NAV_BEGIN = "<!-- LATO reading history: begin -->"
NAV_END = "<!-- LATO reading history: end -->"
KINDS = {
    "para": "paragraph",
    "sub": "paragraph",
    "paragraph": "paragraph",
    "fig": "figure",
    "figure": "figure",
    "tab": "table",
    "tabx": "table",
    "table": "table",
    "eq": "equation",
    "equation": "equation",
    "authors": "authors",
    "contents": "contents",
    "reference": "reference",
    "heading": "heading",
    "section": "section",
}
CLASSES = {
    "paragraph": "paragraph",
    "reference": "reference",
    "paper-figure": "figure",
    "paper-table": "table",
    "equation": "equation",
}


def plain(node):
    return node.get_text(" ", strip=True) if node else ""


def strip_view(html, begin=BEGIN, end=END):
    start = html.find(begin)
    if start < 0:
        return html
    finish = html.find(end, start)
    if finish < 0 or html.find(begin, start + len(begin)) >= 0:
        raise ValueError("Existing reader extension is incomplete or duplicated")
    return html[:start] + html[finish + len(end) :]


def compact_json(obj):
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace("&", r"\u0026")
    )


def image_regions(soup, document, crops):
    """Match pre-rendered images to verified display rectangles in the embedded PDF."""
    regions = {}
    for image in soup.select("main img[data-key]"):
        key = image["data-key"]
        if key in regions:
            continue
        if key in crops:
            page, rect = crops[key]
        elif image.has_attr("data-pdf-rect"):
            page = int(image["data-page"])
            rect = json.loads(image["data-pdf-rect"])
        elif image.get("data-group") == "page" and image.get("data-page"):
            page = int(image["data-page"])
            rect = None
        else:
            continue
        if type(page) is not int or not 1 <= page <= len(document):
            raise ValueError(f"Invalid PDF page for image {key}: {page}")
        bounds = document[page - 1].rect
        if rect is None:
            box = [0, 0, 1, 1]
        else:
            x0, y0, x1, y1 = rect
            if not (0 <= x0 < x1 <= bounds.width + 0.01 and 0 <= y0 < y1 <= bounds.height + 0.01):
                raise ValueError(f"Image {key} falls outside displayed PDF page {page}: {rect}")
            box = [x0 / bounds.width, y0 / bounds.height, min(1, x1 / bounds.width), min(1, y1 / bounds.height)]
        regions[key] = {"page": page, "box": box}
    return regions


def page_numbers(node):
    return list(
        dict.fromkeys(
            int(b["data-view"][4:])
            for b in node.select('[data-view^="page"]')
            if re.fullmatch(r"page[1-9]\d*", b["data-view"])
        )
    )


def collect(soup, mapping):
    raw = mapping.get("blocks", [])
    if not isinstance(raw, list):
        raise ValueError("source map blocks must be an array")
    byid = {r["id"]: r for r in raw}
    if len(byid) != len(raw):
        raise ValueError("Duplicate block IDs in source map")
    section_info = {r["id"]: r for r in mapping.get("sections", []) if "id" in r}
    main = soup.find("main")
    if not main or not main.select_one(".section"):
        raise ValueError("Expected a translation page containing main and .section elements")
    if soup.body.get("data-page-kind") == "explanation":
        raise ValueError("Pass the translation reader, not its companion explanation")
    cover = main.select_one(".cover")
    records = []
    if cover:
        title = plain(cover.select_one(".english-title")) or plain(cover.select_one("h1"))
        records.append(dict(id="pair-title", kind="title", original=title, pages=[1]))
    sections = main.select(":scope > .section:not(.extra)")
    for section in sections:
        sid = section.get("id")
        if not sid or sid == "pages":
            continue
        entries = []
        for el in section.select("[id]"):
            key = el["id"]
            found = next((CLASSES[c] for c in el.get("class", []) if c in CLASSES), None)
            if key not in byid and not found:
                continue
            if any(
                ancestor.get("id") in byid or set(ancestor.get("class", [])).intersection(CLASSES)
                for ancestor in el.parents
                if ancestor is not section and ancestor is not el and ancestor.name != "section"
            ):
                continue
            data = byid.get(key, {})
            if el.select_one(".authors-detail"):
                found = "authors"
            elif el.select_one(".index-table"):
                found = "contents"
            kind = KINDS.get(data.get("kind", data.get("type")), found or "paragraph")
            text = data.get("original", "")
            if isinstance(text, list):
                text = " ".join(str(p) for p in text)
            fallback = el.select_one(".english [lang=en],.english div,.reference-original")
            text = text or plain(fallback)
            if kind == "authors" and not text:
                text = " ".join(
                    n for group in data.get("grouped_authors", {}).values() for n in group
                )
            pages = data.get("pages") or ([data["page"]] if data.get("page") else page_numbers(el))
            refnum = (
                re.search(r"\d+", plain(el.select_one(".reference-num")))
                if kind == "reference"
                else None
            )
            entries.append(
                dict(
                    number=int(refnum[0]) if refnum else None,
                    id=key,
                    kind=kind,
                    original=text,
                    pages=pages,
                    lane=data.get("lane"),
                    rect=data.get("rect"),
                    regions=data.get("regions"),
                )
            )
        if not entries:
            # A hand-authored short section may itself be the only source block.
            text = plain(section.select_one(".english div"))
            data = byid.get(sid, {})
            if text or data or page_numbers(section):
                entries = [
                    dict(
                        id=sid,
                        kind="section",
                        original=text or data.get("original", ""),
                        pages=data.get("pages")
                        or ([data["page"]] if data.get("page") else page_numbers(section)),
                        rect=data.get("rect"),
                        lane=data.get("lane"),
                        regions=data.get("regions"),
                    )
                ]
        first_pages = next((x["pages"][:1] for x in entries if x["pages"]), [])
        heading = section_info.get(sid, {})
        title = heading.get("original_title") or plain(section.select_one(".section-kicker"))
        title = re.sub(r"^原文\s*[·｜|]\s*", "", title)
        if not title or title in ("全文译文", "阅读辅助 · 非原文"):
            title = plain(section.select_one("h2"))
        if not entries or entries[0]["id"] != sid:
            records.append(
                dict(
                    id=sid,
                    kind="heading",
                    original=title,
                    pages=heading.get("pages") or first_pages,
                    rect=heading.get("rect"),
                    regions=heading.get("regions"),
                )
            )
        records.extend(entries)
    return records


def embedded_runtime():
    path = next(ROOT.glob("pdfjs-*.zip"))
    with ZipFile(path) as archive:

        def encode(name):
            return base64.b64encode(archive.read(name)).decode("ascii")

        resources = {}
        notices = []
        for file in archive.namelist():
            filename = Path(file).name
            if filename.startswith("LICENSE"):
                notices.append(file + "\n" + archive.read(file).decode("utf-8", errors="replace"))
            elif file.startswith(("cmaps/", "standard_fonts/", "wasm/")):
                resources[file] = encode(file)
        return dict(
            module=encode("build/pdf.min.mjs"),
            worker=encode("build/pdf.worker.min.mjs"),
            resources=resources,
            licenses="\n\n".join(notices),
            version=json.loads(archive.read("package.json"))["version"],
        )


def at_body_end(html, addition):
    pos = html.lower().rfind("</body>")
    if pos < 0:
        raise ValueError("Reader HTML lacks a closing body tag")
    return html[:pos] + addition + html[pos:]


def atomic_write(output, content, mode_from):
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False
        ) as handle:
            temp = Path(handle.name)
            handle.write(content)
        os.chmod(temp, mode_from.stat().st_mode & 0o777)
        os.replace(temp, output)
    finally:
        if temp and temp.exists():
            temp.unlink()


def explanation_navigation(soup, reader, css, script):
    link = soup.select_one('.page-nav a[data-peer-link="true"]')
    if not link:
        return None
    url = urlsplit(link.get("href", ""))
    name = unquote(url.path)
    if not name or url.scheme or url.netloc or Path(name).name != name:
        return None
    path = reader.parent / name
    if path == reader or not path.is_file():
        return None
    original = path.read_text(encoding="utf-8")
    base = strip_view(original, NAV_BEGIN, NAV_END)
    other = BeautifulSoup(base, "lxml")
    back = other.select_one('.page-nav a[data-peer-link="true"]')
    if not other.body or other.body.get("data-page-kind") != "explanation" or not back:
        return None
    if unquote(urlsplit(back.get("href", "")).path) != reader.name:
        return None
    addition = (
        NAV_BEGIN
        + "<style>"
        + css
        + "</style><script>\n(()=>{\n"
        + script
        + "\nreadingHistory();\n})();\n</script>"
        + NAV_END
    )
    result = at_body_end(base, addition)
    return (path, result) if result != original else None


def build_reader(pdf, reader, source_map=None, output=None):
    """Build the synchronized reader and return its path, page count and mapping statistics."""
    pdf = Path(pdf)
    src = Path(reader).resolve()
    output = Path(output).resolve() if output else src
    if output.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Output must be an HTML file")
    html = strip_view(src.read_text(encoding="utf-8"))
    soup = BeautifulSoup(html, "lxml")
    mapping = json.loads(Path(source_map).read_text(encoding="utf-8")) if source_map else {}
    data = pdf.read_bytes()
    with fitz.open(stream=data, filetype="pdf") as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):
            raise ValueError("Supply a readable, unlocked original PDF")
        if mapping.get("pdf_pages") and mapping["pdf_pages"] != len(doc):
            raise ValueError("PDF page count differs from the source map")
        records = collect(soup, mapping)
        crops = mapping.get("source_crops", {})
        pages = position_blocks(doc, records, crops)
        image_sources = image_regions(soup, doc, crops)
    covered = {i["id"] for p in pages for i in p["items"]}
    unmapped = [r["id"] for r in records if r["id"] not in covered and r["kind"] != "heading"]
    if unmapped:
        raise ValueError(
            "Add original text or explicit source-map pages for unmapped blocks: "
            + ", ".join(unmapped)
        )
    if not any(i["kind"] not in ("title", "heading") for p in pages for i in p["items"]):
        raise ValueError("No translated content was associated with this PDF")
    if any(
        soup.find(id=name)
        for name in ("pair-reader", "pair-title", "pair-data", "pair-open-original")
    ):
        raise ValueError("Translation uses an ID reserved by the parallel reader")
    if src.parent != output.parent:
        for link in soup.select("a[data-peer-link=true]"):
            if link.get("href", "").split("#")[0]:
                raise ValueError(
                    "Keep the output beside the translation so its explanation links remain valid"
                )
    brand = plain(soup.select_one(".brand a")) or pdf.stem
    model = dict(pages=pages, name=pdf.name, brand=brand, imageRegions=image_sources)
    payload = compact_json(
        dict(model=model, pdf=base64.b64encode(data).decode("ascii"), runtime=embedded_runtime())
    )
    additions = (
        (ROOT / "template.html")
        .read_text(encoding="utf-8")
        .replace("@@PAIR_TITLE@@", escape(brand))
        .replace("@@PAIR_DATA@@", payload)
    )
    history_css = (ROOT / "reading-history.css").read_text(encoding="utf-8")
    history_js = (ROOT / "reading-history.js").read_text(encoding="utf-8")
    additions = additions.replace("@@HISTORY_CSS@@", history_css).replace(
        "@@PAIR_HISTORY@@", history_js
    )
    for tag, file in (
        ("@@PAIR_CSS@@", "reader.css"),
        ("@@PAIR_PDF@@", "pdf-renderer.js"),
        ("@@PAIR_ALIGNMENT@@", "page-alignment.js"),
        ("@@PAIR_JS@@", "reader.js"),
    ):
        additions = additions.replace(tag, (ROOT / file).read_text(encoding="utf-8"))
    final = at_body_end(html, BEGIN + additions + END)
    peer = explanation_navigation(soup, src, history_css, history_js) if output == src else None
    atomic_write(output, final, output if output.exists() else src)
    if peer:
        atomic_write(peer[0], peer[1], peer[0])
    return dict(
        output=str(output),
        pages=len(pages),
        mapped=len(covered),
        regions=dict(Counter(i["quality"] for p in pages for i in p["items"])),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf", required=True, type=Path, help="Original PDF, embedded byte-for-byte"
    )
    parser.add_argument(
        "--reader", required=True, type=Path, help="Existing Chinese translation HTML"
    )
    parser.add_argument(
        "--source-map",
        type=Path,
        help="Existing block IDs, original text, pages and optional PDF rectangles",
    )
    parser.add_argument(
        "--output", type=Path, help="Default: update --reader atomically; may be rerun"
    )
    try:
        print(json.dumps(build_reader(**vars(parser.parse_args())), ensure_ascii=False))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"Build failed: {exc}\n")
