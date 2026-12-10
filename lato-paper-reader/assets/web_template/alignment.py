"""Find safe places to insert white space in a PDF without cutting printed content."""

from bisect import bisect_right
from statistics import median

import pymupdf as fitz


def paper_guides(page, items):
    # Work in the displayed page orientation. A small monochrome mask includes raster
    # art, rules and glyph outlines that a text-only analysis would miss.
    scale = min(1.6, 1440 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    w, h = pix.width, pix.height
    ink = pix.samples.translate(bytes([1] * 255 + [0]))
    rows = [ink[y * w : (y + 1) * w] for y in range(h)]
    first = [x for row in rows if (x := row.find(b"\1")) >= 0]
    last = [x for row in rows if (x := row.rfind(b"\1")) >= 0]
    rounded = lambda x: round(x, 7)
    extent = [min(first) / w, (1 + max(last)) / w] if first else [0, 1]
    # Never split the interior of a figure, table, formula or interactive PDF link,
    # even when its background happens to contain a white stripe.
    protected = [
        item["box"]
        for item in items
        if item["kind"] in ("figure", "table", "equation") and item["quality"] != "page"
    ]
    for link in page.get_links():
        rect = link.get("from")
        if rect:
            protected.append(
                [
                    rect.x0 / page.rect.width,
                    rect.y0 / page.rect.height,
                    rect.x1 / page.rect.width,
                    rect.y1 / page.rect.height,
                ]
            )

    lanes = {}
    for lane, fallback in (
        ("left", [0.08, 0.485]),
        ("right", [0.515, 0.92]),
        ("full", [0.08, 0.92]),
    ):
        spans = [
            b["box"]
            for b in items
            if b["lane"] == lane
            and b["kind"] in ("reference", "paragraph")
            and b["quality"] == "text"
            and b["box"][2] - b["box"][0] > (0.45 if lane == "full" else 0.17)
        ]
        lanes[lane] = (
            [median(b[0] for b in spans), median(b[2] for b in spans)] if spans else fallback
        )
    both = all(
        any(i["lane"] == side and i["quality"] != "page" for i in items)
        for side in ("left", "right")
    )
    if both:
        lanes["full"] = [lanes["left"][0], lanes["right"][1]]
    gutter = min(0.57, max(0.43, (lanes["left"][1] + lanes["right"][0]) / 2))
    gx = max(1, min(w - 1, round(gutter * w)))
    gutter = gx / w

    def clear_rows(x0, x1):
        clean = bytearray(int(row.find(b"\1", x0, x1) < 0) for row in rows)
        for left, top, right, bottom in protected:
            if right * w <= x0 or left * w >= x1:
                continue
            a, b = max(0, int(top * h)), min(h, int(bottom * h) + 1)
            if a < b:
                clean[a:b] = bytes(b - a)
        return clean

    def gaps(clear):
        # Interval midpoints of at least two blank raster rows give rounding room at any zoom.
        result = []
        a = 0
        while a < h:
            if not clear[a]:
                a += 1
                continue
            b = clear.find(b"\0", a)
            if b < 0:
                b = h
            if b - a >= 2:
                result.append((a, b))
            a = b
        return result

    all_gaps = gaps(clear_rows(0, w))
    gutter_clear = clear_rows(max(0, gx - 1), min(w, gx + 2))
    centers = [0] + [(a + b) // 2 for a, b in all_gaps if a > 0 and b < h] + [h]
    full_anchors = [i["box"][1] * h for i in items if i["lane"] == "full"]
    zones = []
    for a, b in zip(centers, centers[1:]):
        two = (
            both
            and gutter_clear.find(b"\0", a, b) < 0
            and not any(a <= y < b for y in full_anchors)
        )
        if zones and zones[-1][2] == two:
            zones[-1] = (zones[-1][0], b, two)
        else:
            zones.append((a, b, two))

    left_gaps = gaps(clear_rows(0, gx)) if both else []
    right_gaps = gaps(clear_rows(gx, w)) if both else []

    def breaks(a, b, side, whites):
        # Pick the latest safe cut immediately above each source anchor. Raw ink inside
        # a paragraph or drawing is never stretched, even if the translation is longer.
        lane_items = sorted(
            {
                min(h - 1, max(0, item["box"][1] * h))
                for item in items
                if (side == "full" or item["lane"] == side) and item["quality"] != "page"
            }
        )
        starts = [lo for lo, hi in whites]
        cuts = [a]
        for y in lane_items:
            if not a < y < b:
                continue
            pos = bisect_right(starts, y - 1) - 1
            if pos < 0:
                continue
            lo, hi = whites[pos]
            cut = min(int(y), hi - 1)
            if cut - lo < 1 or y - cut > max(6, 0.027 * h) or cut <= cuts[-1] + 1:
                continue
            cuts.append(cut)
        return [rounded(v / h) for v in [*cuts, b]]

    bands = []
    for a, b, two in zones:
        columns = (
            [breaks(a, b, "left", left_gaps), breaks(a, b, "right", right_gaps)]
            if two
            else [breaks(a, b, "full", all_gaps)]
        )
        bands.append(columns)
    return dict(
        ink=[rounded(x) for x in extent],
        gutter=rounded(gutter),
        columns={k: [rounded(x) for x in v] for k, v in lanes.items()},
        bands=bands,
    )
