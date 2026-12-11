#!/usr/bin/env python3
"""Extract PDF page text, render all pages, and crop verified rectangles with PyMuPDF."""
import argparse
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--page-dpi", type=int, default=144)
    parser.add_argument("--crop-dpi", type=int, default=300)
    parser.add_argument("--crops", type=Path, help="JSON list: key, page (1-based), rect [x0,y0,x1,y1] in PDF points, group, alt")
    args = parser.parse_args()
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            parser.exit(1, "PyMuPDF is required; use an available PDF runtime or install pymupdf.\n")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "pages").mkdir(exist_ok=True)
    (args.out / "crops").mkdir(exist_ok=True)
    images, texts = [], []
    with fitz.open(args.pdf) as doc:
        if doc.needs_pass:
            parser.exit(1, "The PDF requires a password.\n")
        for n, page in enumerate(doc, 1):
            filename = f"pages/page{n}.png"
            page.get_pixmap(dpi=args.page_dpi, alpha=False).save(args.out / filename)
            images.append({"key": f"page{n}", "path": filename, "group": "page", "page": n, "alt": f"{args.pdf.name} 第 {n} 页", "label": f"原 PDF · 第 {n} 页"})
            texts.append({"page": n, "width": page.rect.width, "height": page.rect.height, "rotation": page.rotation, "text": page.get_text(sort=True), "blocks": page.get_text("blocks", sort=True)})
        specs = json.loads(args.crops.read_text(encoding="utf-8")) if args.crops else []
        seen = {v["key"] for v in images}
        for spec in specs:
            key, n = spec["key"], spec["page"]
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key) or key in seen:
                raise ValueError(f"Invalid/duplicate crop key: {key}")
            if type(n) is not int or not 1 <= n <= len(doc):
                raise ValueError(f"Invalid page for {key}: {n}")
            page = doc[n - 1]
            rect = fitz.Rect(spec["rect"])
            if rect.is_empty or rect.is_infinite or not page.rect.contains(rect):
                raise ValueError(f"Crop outside page or empty: {key}")
            filename = f"crops/{key}.png"
            page.get_pixmap(dpi=args.crop_dpi, clip=rect, alpha=False).save(args.out / filename)
            images.append({"key": key, "path": filename, "group": spec.get("group", "fig"), "page": n, "rect": list(rect), "alt": spec["alt"], "label": spec.get("label", spec["alt"])})
            seen.add(key)
        (args.out / "page-text.json").write_text(json.dumps(texts, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.out / "images.json").write_text(json.dumps({"images": images}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pages": len(texts), "crops": len(specs), "manifest": str((args.out / "images.json").resolve())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
