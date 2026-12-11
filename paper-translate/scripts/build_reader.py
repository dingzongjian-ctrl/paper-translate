#!/usr/bin/env python3
"""Build offline paper reading pages from authored fragments and local images."""
import argparse
import base64
from collections import Counter
import hashlib
from html import escape
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

TOKEN = re.compile(r"@@([A-Z_]+)@@")
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*\Z")
MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


class Embedder(HTMLParser):
    def __init__(self, images):
        super().__init__(convert_charrefs=False)
        self.images, self.output, self.used = images, [], set()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "iframe", "object", "embed", "base", "link", "style"}:
            raise ValueError(f"Unsupported executable/external tag in content: {tag}")
        a = dict(attrs)
        for k, v in attrs:
            if k.lower().startswith("on") or (k in {"href", "src", "xlink:href"} and re.match(r"\s*(javascript|vbscript):", v or "", re.I)):
                raise ValueError(f"Unsafe content attribute: {k}")
            if k == "style" and re.search(r"url\s*\(|@import", v or "", re.I):
                raise ValueError("Keep image assets in img[data-key], not CSS URLs")
        if tag == "img":
            key = a.get("data-key")
            if key not in self.images:
                raise ValueError(f"Image has no registered data-key: {key}")
            spec = self.images[key]
            a.update({"src": spec["uri"], "alt": spec["alt"], "data-group": spec["group"], "data-label": spec["label"], "loading": "lazy", "decoding": "async"})
            a.pop("srcset", None)
            if spec.get("page"):
                a["data-page"] = str(spec["page"])
            if "rect" in spec:
                a["data-pdf-rect"] = json.dumps(spec["rect"], separators=(",", ":"))
            self.used.add(key)
        elif tag in {"audio", "video", "source"}:
            raise ValueError("This reader builder supports embedded images, not remote media")
        rendered = " ".join(k if v is None else f'{k}="{escape(str(v), quote=True)}"' for k, v in a.items())
        self.output.append(f"<{tag}{' ' if rendered else ''}{rendered}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in {"img", "br", "hr", "input", "meta", "wbr"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        self.output.append(f"</{tag}>")

    def handle_data(self, data):
        self.output.append(data)

    def handle_entityref(self, name):
        self.output.append(f"&{name};")

    def handle_charref(self, name):
        self.output.append(f"&#{name};")

    def handle_comment(self, data):
        self.output.append(f"<!--{data}-->")


class LinkAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.links, self.views, self.image_keys = [], [], [], set()
        self.id_tags, self.peer_links = {}, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
            self.id_tags[a["id"]] = tag
        if a.get("href", "").startswith("#") and a["href"] != "#":
            self.links.append(unquote(a["href"][1:]))
        if a.get("data-peer-link") == "true":
            self.peer_links.append(a.get("href", ""))
        if a.get("data-view"):
            self.views.append(a["data-view"])
        if tag == "img" and a.get("data-key"):
            self.image_keys.add(a["data-key"])


def load_images(config, base):
    entries = [(item, base) for item in config.get("images", [])]
    for filename in config.get("image_manifests", []):
        path = (base / filename).resolve()
        manifest = json.loads(path.read_text(encoding="utf-8"))
        entries.extend((item, path.parent) for item in manifest["images"])
    images = {}
    for item, root in entries:
        key = item["key"]
        if not KEY.fullmatch(key) or key in images:
            raise ValueError(f"Invalid or duplicate image key: {key}")
        path = (root / item["path"]).resolve()
        mime = MIMES.get(path.suffix.lower())
        if not mime:
            raise ValueError(f"Use PNG/JPEG/WebP/GIF for source crops: {path}")
        group = item.get("group", "fig")
        page = item.get("page")
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError(f"Invalid one-based page for {key}")
        if "rect" in item:
            rect = item["rect"]
            if (page is None or not isinstance(rect, list) or len(rect) != 4
                    or not all(type(v) in (int, float) and math.isfinite(v) for v in rect)
                    or not (0 <= rect[0] < rect[2] and 0 <= rect[1] < rect[3])):
                raise ValueError(f"Invalid PDF display rectangle for {key}")
        if group == "page" and (page is None or key != f"page{page}"):
            raise ValueError("Page screenshots must use key=pageN and page=N")
        images[key] = {**item, "group": group, "alt": item["alt"], "label": item.get("label", item["alt"]), "uri": f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")}
    for key, item in images.items():
        if item.get("page") and f"page{item['page']}" not in images:
            raise ValueError(f"{key} links to a missing page screenshot; add page{item['page']} or omit page")
    return images


def render(config, base, images, page_kind="translation", page_nav="", include_pages=True, allow_unused=False):
    e = lambda value: escape(str(value), quote=True)
    toc, sections, extra_ids = [], [], set()
    for section in config["sections"]:
        sid = section["id"]
        if not KEY.fullmatch(sid):
            raise ValueError(f"Invalid section id: {sid}")
        extra = section.get("kind") == "extra"
        if extra:
            extra_ids.add(sid)
        if ("body_html" in section) == ("body_file" in section):
            raise ValueError(f"{sid}: supply exactly one of body_html/body_file")
        body = section.get("body_html") if "body_html" in section else (base / section["body_file"]).read_text(encoding="utf-8")
        cls = ' class="sub"' if section.get("toc_level", 0) else ""
        marker = ' data-extra="true"' if extra else ""
        toc.append(f'<a href="#{sid}"{cls}{marker}>{e(section["title"])}</a>')
        kicker = section.get("kicker", "阅读辅助 · 非原文" if extra else "全文译文")
        sections.append(f'<section class="section{" extra" if extra else ""}" id="{sid}"><div class="section-kicker">{e(kicker)}</div><h2>{e(section["title"])}</h2>{body}</section>')
    pages = sorted((v for v in images.values() if v["group"] == "page"), key=lambda v: v["page"])
    if pages and include_pages:
        toc.append(f'<a href="#pages">{len(pages)} 页原文截图</a>')
        cards = "".join(f'<button data-view="{v["key"]}" aria-label="打开原文第 {v["page"]} 页"><img data-key="{v["key"]}"><span>第 {v["page"]} 页</span></button>' for v in pages)
        sections.append(f'<section class="section" id="pages"><div class="section-kicker">原文截图 · 核对</div><h2>原 PDF 页面（{len(pages)} 页）</h2><p>点击页面放大，可切换前后页或查看原尺寸。</p><div class="page-gallery">{cards}</div></section>')
    status = config.get("coverage_status", "partial")
    if status not in {"complete", "partial"}:
        raise ValueError("coverage_status must be complete or partial")
    if status == "partial" and not config.get("coverage_note"):
        raise ValueError("Partial readers need a visible coverage_note")
    badges = (["全文已核对" if status == "complete" else "部分内容 / 样式预览"] if page_kind == "translation" else ["论文讲解 · 非原文", "Motivation → Insight → Method"]) + config.get("edition", [])
    section_images = LinkAudit()
    section_images.feed(''.join(sections))
    counts = Counter(images[key]["group"] for key in section_images.image_keys if key in images)
    for group, label in [("page", "页原文截图"), ("fig", "幅图"), ("table", "张原表"), ("eq", "条公式截图")]:
        if counts[group] and page_kind == "translation":
            badges.append(f"{counts[group]} {label}")
    links = []
    for link in config.get("quick_links", []):
        target = link["target"].lstrip("#")
        marker = ' data-extra="true"' if target in extra_ids else ""
        links.append(f'<a href="#{e(target)}"{marker}>{e(link["label"])}</a>')
    guide = config["reading_guide_html"]
    if config.get("coverage_note"):
        guide += f'<p><b>覆盖情况：</b>{e(config["coverage_note"])}</p>'
    eyebrow = "全文译读 / YOUR PAPER, ANNOTATED" if page_kind == "translation" else "论文讲解 / THE REASONING BEHIND THE PAPER"
    cover = f'''<header class="cover"><div class="eyebrow">{eyebrow}</div>
<h1>{e(config['title_zh'])}</h1><div class="english-title" lang="en">{e(config.get('title_en', ''))}</div>
<p class="authors">{config.get('authors_html', '')}</p><div class="affiliations">{config.get('affiliations_html', '')}</div>
<div class="edition">{''.join('<span>'+e(b)+'</span>' for b in badges)}</div><div class="reading-guide">{guide}</div>
<div class="quick-links">{''.join(links)}</div></header>'''
    footer = config.get("footer_html", f'依据 {e(config.get("source_label", "用户提供的原文"))} 制作。中文译文与补充讲解分别标识。')
    fragments = {"TOC_HTML": "".join(toc), "COVER_HTML": cover, "SECTIONS_HTML": "\n".join(sections), "FOOTER_HTML": footer, "PAGE_NAV_HTML": page_nav}
    used = set()
    for name, value in fragments.items():
        parser = Embedder(images)
        parser.feed(value)
        parser.close()
        fragments[name] = "".join(parser.output)
        used.update(parser.used)
    unused = set(images) - used
    if unused and not allow_unused:
        raise ValueError(f"Registered images absent from reader: {sorted(unused)}")
    fragments.update({"DOCUMENT_TITLE": e(config['short_title'] + ('｜中文全文翻译与精读' if page_kind == 'translation' else '｜论文讲解')), "BRAND": e(config['short_title']), "SUBTITLE": e(config.get('subtitle', '中文全文翻译 · 论文精读')), "STORAGE_KEY": e(config.get('storage_key', 'paper-reader-' + hashlib.sha256(config['title_zh'].encode()).hexdigest()[:12])), "PAGE_KIND": page_kind, "TOOLBAR_HINT": "图表点击即可放大" if page_kind == "translation" else "从问题到洞见，再到方法"})
    template = (Path(__file__).resolve().parent.parent / "assets" / "reader-template.html").read_text(encoding="utf-8")
    result = TOKEN.sub(lambda match: fragments[match.group(1)], template)
    audit = audit_document(result)
    return result, {"sections": len(config["sections"]), "images": len(used), "coverage_status": status}, audit


def audit_document(result):
    audit = LinkAudit()
    audit.feed(result)
    duplicates = [k for k, n in Counter(audit.ids).items() if n > 1]
    missing_links = set(audit.links) - set(audit.ids)
    missing_views = set(audit.views) - audit.image_keys
    if duplicates or missing_links or missing_views:
        raise ValueError(f"Broken document: duplicate ids={duplicates}, missing anchors={sorted(missing_links)}, missing viewers={sorted(missing_views)}")
    return audit


class BacklinkInjector(HTMLParser):
    """Preserve authored markup and insert reciprocal links into source blocks."""
    def __init__(self, backlinks):
        super().__init__(convert_charrefs=False)
        self.backlinks, self.parts = backlinks, []

    def handle_starttag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())
        sid = dict(attrs).get("id")
        if sid in self.backlinks:
            self.parts.append('<span class="story-backlinks" aria-label="相关论文讲解">' + "".join(self.backlinks[sid]) + '</span>')

    def handle_startendtag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")


def peer_link(filename, anchor, label):
    href = quote(filename, safe="") + "#" + quote(anchor, safe="")
    return f'<a data-peer-link="true" href="{href}">{escape(label)}</a>'


def navigation(kind, translation, explanation):
    parts = []
    for item, filename, label in [("explanation", explanation, "论文讲解"), ("translation", translation, "全文翻译")]:
        parts.append(f'<span aria-current="page">{label}</span>' if kind == item else peer_link(filename, "start", label))
    return '<nav class="page-tabs" aria-label="切换阅读页面">' + ''.join(parts) + '</nav>'


def explanation_config(config, base, source_audit, translation_name, explanation_name):
    spec = config["explanation"]
    for field in ["problem", "thesis"]:
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise ValueError(f"explanation.{field} must be a substantive nonempty string")
    roles = [section.get("role") for section in spec["sections"]]
    if roles != ["motivation", "insight", "method"]:
        raise ValueError("explanation.sections must follow motivation, insight, method exactly")
    result = dict(config)
    result.update({"title_zh": spec.get("title_zh", config["title_zh"]), "subtitle": "论文讲解 · Motivation → Insight → Method", "edition": [], "sections": [], "quick_links": [], "reading_guide_html": '<p class="problem-statement"><b>要解决的问题：</b>' + escape(spec["problem"]) + '</p><p class="story-bridge">' + escape(spec["thesis"]) + '</p><p>本页为对论文的组织与讲解，非逐字译文。每个讲解点均可定位到全文翻译中的依据。</p>', "footer_html": '本页为论文讲解，非原文；作者陈述、教学示例与解读推断在正文分别说明。'})
    # Share appearance settings, but the template isolates the translation reading mode.
    result["storage_key"] = config.get("storage_key", 'paper-reader-' + hashlib.sha256(config['title_zh'].encode()).hexdigest()[:12])
    backlinks = {}
    role_labels = {"motivation": "Motivation｜为什么需要解决它", "insight": "Insight｜作者抓住了什么", "method": "Method｜如何把洞见做成方法"}
    allowed_targets = {"article", "section", "figure", "div", "p", "li"}
    for section in spec["sections"]:
        role = section["role"]
        if not section.get("nodes"):
            raise ValueError(f"explanation.{role} needs at least one explained node")
        bodies = []
        for node in section["nodes"]:
            nid, title = node["id"], node["title"]
            if not KEY.fullmatch(nid) or not title.strip():
                raise ValueError(f"Invalid explanation node: {nid}")
            if ("body_html" in node) == ("body_file" in node):
                raise ValueError(f"{nid}: supply exactly one of body_html/body_file")
            body = node["body_html"] if "body_html" in node else (base / node["body_file"]).read_text(encoding="utf-8")
            if not body.strip() or not node.get("sources"):
                raise ValueError(f"{nid} needs explanation prose and at least one source")
            sources, seen = [], set()
            for source in node["sources"]:
                sid, label = source["id"], source["label"]
                if source_audit.id_tags.get(sid) not in allowed_targets or not label.strip():
                    raise ValueError(f"{nid}: source {sid} must identify a real translation content block with a readable label")
                if sid in seen:
                    continue
                seen.add(sid)
                sources.append(peer_link(translation_name, sid, "查看译文 · " + label))
                backlinks.setdefault(sid, []).append(peer_link(explanation_name, nid, "相关讲解 · " + title))
            bodies.append(f'<article class="story-node" id="{nid}"><h3>{escape(title)}</h3>{body}<div class="evidence-links" aria-label="原文依据">' + ''.join(sources) + '</div></article>')
        result["sections"].append({"id": role, "title": section.get("title", role_labels[role]), "kicker": "论文讲解 · 非原文", "body_html": ''.join(bodies)})
        result["quick_links"].append({"target": role, "label": role.capitalize()})
    return result, backlinks


def validate_peer_links(pages):
    for filename, (html, audit) in pages.items():
        for href in audit.peer_links:
            url = urlsplit(href)
            target, anchor = unquote(url.path), unquote(url.fragment)
            if url.scheme or url.netloc or url.query or target not in pages or anchor not in pages[target][1].ids:
                raise ValueError(f"Broken cross-page link in {filename}: {href}")


def build(config_path, output, explanation_output=None):
    config_path, output = config_path.resolve(), output.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    base = config_path.parent
    images = load_images(config, base)
    if "explanation" not in config:
        if explanation_output:
            raise ValueError("--explanation-output requires explanation content in the config")
        html, stats, _ = render(config, base, images)
        outputs = [(output, html, stats)]
    else:
        name = output.stem.removesuffix("_中文精读") + "_论文讲解.html"
        peer = explanation_output.resolve() if explanation_output else output.with_name(name)
        if peer == output or peer.parent != output.parent:
            raise ValueError("The two HTML outputs must be distinct files in the same directory")
        translation, stats, source_audit = render(config, base, images, page_nav=navigation("translation", output.name, peer.name), allow_unused=True)
        story_config, backlinks = explanation_config(config, base, source_audit, output.name, peer.name)
        story, story_stats, story_audit = render(story_config, base, images, page_kind="explanation", page_nav=navigation("explanation", output.name, peer.name), include_pages=False, allow_unused=True)
        unused = set(images) - source_audit.image_keys - story_audit.image_keys
        if unused:
            raise ValueError(f"Registered images absent from both pages: {sorted(unused)}")
        injector = BacklinkInjector(backlinks)
        injector.feed(translation)
        injector.close()
        translation = ''.join(injector.parts)
        translation_audit = audit_document(translation)
        validate_peer_links({output.name: (translation, translation_audit), peer.name: (story, story_audit)})
        outputs = [(output, translation, stats), (peer, story, story_stats)]
    # Validate both pages and the reciprocal mapping before writing either output.
    reports = []
    for path, html, stats in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        reports.append({"output": str(path), "bytes": path.stat().st_size, **stats})
    print(json.dumps({"pages": reports, "linked": len(outputs) == 2}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--explanation-output", type=Path, help="Optional second filename; must be beside the translation")
    args = parser.parse_args()
    try:
        build(args.config, args.output, args.explanation_output)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Build failed: {exc}\n")


if __name__ == "__main__":
    main()
