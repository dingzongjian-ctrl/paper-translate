"""Locate existing translation blocks in the physical, rotated PDF page coordinate system."""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher

import pymupdf as fitz

if __package__:
    from .alignment import paper_guides
else:
    from alignment import paper_guides


def normalize(text):
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return "".join(c for c in text if c.isalnum())


def clean_original(text):
    return normalize(re.sub(r"\$[^$]*\$|¤\d+¤", " ", text))


def bounds(boxes):
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


def samples(s, size):
    if len(s) <= size:
        return [(0, s)]
    offsets = sorted({0, (len(s) - size) // 3, 2 * (len(s) - size) // 3, len(s) - size})
    return [(i, s[i : i + size]) for i in offsets]


class PaperPositions:
    def __init__(self, document):
        self.document = document
        self.pages = []
        self.index = defaultdict(set)
        for number, page in enumerate(document, 1):
            w, h = page.rect.width, page.rect.height
            lines = []
            labels = {}
            blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)[
                "blocks"
            ]
            for block in blocks:
                for line in block.get("lines", []):
                    original = "".join(s["text"] for s in line["spans"])
                    value = normalize(original)
                    if not value:
                        continue
                    rect = fitz.Rect(line["bbox"]) * page.rotation_matrix
                    box = [
                        max(0, rect.x0 / w),
                        max(0, rect.y0 / h),
                        min(1, rect.x1 / w),
                        min(1, rect.y1 / h),
                    ]
                    if box[0] >= box[2] or box[1] >= box[3]:
                        continue
                    lines.append((value, box))
                    marker = re.match(r"^\s*\[(\d+)\](?:\s|$)", original)
                    if marker:
                        labels.setdefault(int(marker[1]), box)
                    for i in range(len(value) - 8):
                        self.index[value[i : i + 9]].add(number)
            narrow = [b for t, b in lines if len(t) >= 16 and b[2] - b[0] > 0.17]
            left = [b for b in narrow if b[2] <= 0.53 and b[0] <= 0.29]
            right = [b for b in narrow if b[0] >= 0.47 and b[2] >= 0.71]
            # A short final column is still a column when writing occurs alongside
            # the left column at two baselines. A centred heading alone is not evidence.
            adjoining = {
                round(a[1], 3) for a in left if any(abs(a[1] - b[1]) <= 0.025 for b in right)
            }
            two = (len(left) >= 3 and len(right) >= 3) or (
                len(left) >= 2 and len(right) >= 2 and len(adjoining) >= 2
            )
            self.pages.append(dict(width=w, height=h, two=two, lines=lines, labels=labels))
        self.outline = document.get_toc(simple=False)

    def likely_pages(self, text):
        counts = Counter()
        for i in range(0, len(text) - 8, 9):
            hit = self.index.get(text[i : i + 9], ())
            if len(hit) <= 8:
                counts.update(hit)
        return [
            n
            for n, count in counts.most_common(3)
            if count >= max(1, counts.most_common(1)[0][1] * 0.30)
        ]

    def normalize_rect(self, page, rect):
        if len(rect) != 4 or not all(
            isinstance(v, (int, float)) and math.isfinite(v) for v in rect
        ):
            raise ValueError(f"Invalid PDF rectangle on page {page}: {rect}")
        p = self.pages[page - 1]
        x0, y0, x1, y1 = rect
        if not (0 <= x0 < x1 <= p["width"] + 0.01 and 0 <= y0 < y1 <= p["height"] + 0.01):
            raise ValueError(f"Rectangle falls outside displayed page {page}: {rect}")
        return [x0 / p["width"], y0 / p["height"], x1 / p["width"], y1 / p["height"]]

    def lane(self, page, box):
        if not self.pages[page - 1]["two"]:
            return "full"
        if box[2] <= 0.535 and box[0] < 0.46:
            return "left"
        if box[0] >= 0.47:
            return "right"
        return "full"

    def locate(self, text, pages, split, prose=False):
        target = clean_original(text)
        if not target:
            return []
        given = bool(pages)
        candidates = pages or self.likely_pages(target)
        parts = []
        for pg in candidates:
            hits = []
            for line, box in self.pages[pg - 1]["lines"]:
                if prose:
                    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                    if any(
                        a <= x <= c and b <= y <= d
                        for a, b, c, d in self.pages[pg - 1].get("graphics", ())
                    ):
                        continue
                pos = target.find(line)
                if pos >= 0 and len(line) >= min(14, len(target)):
                    hits.append((pos, pos + len(line), box))
                    continue
                if len(target) <= len(line) and len(target) >= 4 and target in line:
                    hits.append((0, len(target), box))
                    continue
                size = min(17, max(9, len(line) // 3))
                matches = [
                    (target.find(v), off, len(v))
                    for off, v in samples(line, size)
                    if len(v) >= 8 and v in target
                ]
                if not matches:
                    continue
                # Compare the actual surrounding characters, not just an isolated shared phrase.
                pos, off, _ = matches[0]
                lo = max(0, pos - off - 7)
                hi = min(len(target), pos + len(line) - off + 7)
                similar = SequenceMatcher(
                    None, line, target[lo:hi], autojunk=False
                ).find_longest_match()
                needed = min(len(line), len(target))
                if similar.size >= max(9, needed * 0.57) or (
                    similar.size >= 18
                    and (lo + similar.b == 0 or lo + similar.b + similar.size == len(target))
                ):
                    hits.append((lo + similar.b, lo + similar.b + similar.size, box))
            if not split:
                exact = [hit for hit in hits if hit[:2] == (0, len(target))]
                if exact:
                    hits = exact
            clusters = []
            for lane in ("left", "right", "full"):
                lines = sorted(
                    (h for h in hits if self.lane(pg, h[2]) == lane), key=lambda h: h[2][1]
                )
                current = []
                for hit in lines:
                    if current and hit[2][1] - current[-1][2][3] > 0.046:
                        clusters.append((lane, current))
                        current = []
                    current.append(hit)
                if current:
                    clusters.append((lane, current))
            ranked = []
            for lane, cluster in clusters:
                # A heading can repeat words from the opening sentence immediately below it.
                # Anchor the paragraph to its actual first line when that line is present.
                for idx, (a, b, _) in enumerate(cluster):
                    if (
                        split
                        and a == 0
                        and b >= min(18, len(target))
                        and all(earlier[0] > 0 for earlier in cluster[:idx])
                    ):
                        cluster = cluster[idx:]
                        break
                covered = set()
                for a, b, _ in cluster:
                    covered.update(range(a, b))
                ranked.append((len(covered), lane, cluster, covered))
            used = set()
            for weight, lane, cluster, covered in sorted(ranked, key=lambda g: g[0], reverse=True):
                distinct = len(covered - used)
                if used and (
                    not split
                    or distinct < max(min(38, len(target) * 0.075), 8)
                    or distinct < 0.83 * weight
                ):
                    continue
                if used and any(p["page"] == pg and p["lane"] == lane for p in parts):
                    continue
                used.update(covered)
                parts.append(
                    dict(
                        page=pg,
                        box=bounds([h[2] for h in cluster]),
                        lane=lane,
                        quality="text",
                        begin=min(covered) / len(target),
                        weight=weight,
                    )
                )
        if parts and not split:
            parts = [max(parts, key=lambda p: p["weight"])]
        if parts and not given and split:
            # A short repeated reference elsewhere must not scatter a paragraph across the paper.
            strongest = max(parts, key=lambda p: p["weight"])
            parts = [p for p in parts if abs(p["page"] - strongest["page"]) <= 1]
        if split:
            # A brief repeated phrase above and to the left of the paragraph's real
            # opening cannot continue text which starts later in the right column.
            strong_right = {p["page"]: p for p in parts if p.get("lane") == "right"}
            parts = [
                p
                for p in parts
                if not (
                    p.get("lane") == "left"
                    and (right := strong_right.get(p["page"]))
                    and p["begin"] > right["begin"]
                    and p["box"][1] < right["box"][1]
                    and p["weight"] < right["weight"] * 0.4
                )
            ]
        return parts

    def heading(self, title, nearby):
        key = normalize(
            re.sub(r"^(?:Appendix\s+)?(?:[A-Z]|\d+)(?:\.\d+)*[.:\s]+", "", title, flags=re.I)
        )
        best = None
        for _, name, page, dest in self.outline:
            text = normalize(name)
            score = SequenceMatcher(None, key, text).ratio()
            distance = min((abs(page - hint) for hint in nearby), default=0)
            if not best or (score, -distance) > (best[0], -best[3]):
                best = (score, page, dest, distance)
        if best and best[0] >= 0.85 and 1 <= best[1] <= len(self.pages):
            pg = best[1]
            point = best[2].get("to")
            if point and best[2].get("kind") == fitz.LINK_NAMED:
                page = self.document[pg - 1]
                point = point * page.transformation_matrix * page.rotation_matrix
            lines = self.pages[pg - 1]["lines"]
            labels = [box for line, box in lines if line == normalize(title)]
            if not labels:
                labels = [
                    box
                    for line, box in lines
                    if line.endswith(key)
                    and len(line) - len(key) <= 7
                    and not any(
                        a <= (box[0] + box[2]) / 2 <= c and b <= (box[1] + box[3]) / 2 <= d
                        for a, b, c, d in self.pages[pg - 1].get("graphics", ())
                    )
                ]
            if labels:
                label = (
                    min(labels, key=lambda b: abs(b[1] - point.y / self.pages[pg - 1]["height"]))
                    if point
                    else labels[0]
                )
                return [dict(page=pg, box=label, begin=0, quality="text")]
            hits = self.locate(title, [pg], False, True) or self.locate(key, [pg], False, True)
            if hits:
                return hits
            if point:
                p = self.pages[pg - 1]
                x = max(0.02, min(0.92, point.x / p["width"]))
                y = max(0.015, min(0.96, point.y / p["height"]))
                return [
                    dict(
                        page=pg,
                        box=[x, y, min(0.96, x + 0.34), min(0.99, y + 0.02)],
                        begin=0,
                        quality="outline",
                    )
                ]
        return []


def position_blocks(document, records, crops):
    pdf = PaperPositions(document)
    for record in records:
        if record["kind"] not in ("figure", "table", "equation"):
            continue
        rectangles = [(r["page"], r["rect"]) for r in record.get("regions") or ()]
        if not rectangles and record.get("rect") and record.get("pages"):
            rectangles = [(record["pages"][0], record["rect"])]
        if not rectangles and record["id"] in crops:
            rectangles = [crops[record["id"]]]
        for pg, rect in rectangles:
            if isinstance(pg, int) and 1 <= pg <= len(document):
                pdf.pages[pg - 1].setdefault("graphics", []).append(pdf.normalize_rect(pg, rect))
    all_items = []
    short_occurrences = Counter()
    for order, rec in enumerate(records):
        key = rec["id"]
        pages = list(dict.fromkeys(rec.get("pages") or []))
        if any(type(n) is not int or not 1 <= n <= len(document) for n in pages):
            raise ValueError(f"{key}: invalid one-based PDF pages {pages}")
        parts = []
        marks = rec.get("regions") or []
        if not marks and rec.get("rect") and pages:
            marks = [dict(page=pages[0], rect=rec["rect"])]
        if not marks and key in crops:
            pg, rect = crops[key]
            marks = [dict(page=pg, rect=rect)]
        for marker in marks:
            num = marker["page"]
            if type(num) is not int or not 1 <= num <= len(document):
                raise ValueError(f"{key}: invalid region page {num}")
            break_at = marker.get("start", len(parts) / len(marks))
            if not isinstance(break_at, (float, int)) or not 0 <= break_at < 1:
                raise ValueError(f"{key}: invalid region start {break_at}")
            parts.append(
                dict(
                    page=num,
                    box=pdf.normalize_rect(num, marker["rect"]),
                    quality="rect",
                    begin=break_at,
                    lane=marker.get("lane") or rec.get("lane"),
                )
            )
        if not parts and rec["kind"] == "reference" and rec.get("number") is not None:
            for pg in pages or pdf.likely_pages(clean_original(rec["original"])):
                p = pdf.pages[pg - 1]
                first = p["labels"].get(rec["number"])
                if not first:
                    continue
                lane = pdf.lane(pg, first)
                ends = [
                    box[1]
                    for box in p["labels"].values()
                    if box[1] > first[1] + 0.003 and pdf.lane(pg, box) == lane
                ]
                last = min(ends) if ends else min(0.94, first[1] + 0.072)
                right = 0.485 if lane == "left" else 0.91
                parts = [
                    dict(
                        page=pg,
                        box=[first[0], first[1], max(first[2], right), max(first[3], last - 0.002)],
                        begin=0,
                        quality="text",
                    )
                ]
                break
        if not parts and rec["kind"] == "heading":
            nearby = pages or next(
                (r["pages"][:1] for r in records[order + 1 :] if r.get("pages")), []
            )
            parts = pdf.heading(rec["original"], nearby)
        if not parts and rec["kind"] == "paragraph" and len(pages) == 1:
            text = clean_original(rec["original"])
            if 3 <= len(text) <= 12:
                pg = pages[0]
                matches = [box for line, box in pdf.pages[pg - 1]["lines"] if line.startswith(text)]
                matches.sort(key=lambda b: (pdf.lane(pg, b) == "right", b[1], b[0]))
                occurrence = (pg, text)
                if len(matches) > 1 and short_occurrences[occurrence] < len(matches):
                    parts = [
                        dict(
                            page=pg,
                            box=matches[short_occurrences[occurrence]],
                            quality="text",
                            begin=0,
                        )
                    ]
                    short_occurrences[occurrence] += 1
        if not parts:
            split = rec["kind"] in ("paragraph", "reference")
            parts = pdf.locate(
                rec["original"], pages, split, rec["kind"] in ("paragraph", "reference", "heading")
            )
            found = {p["page"] for p in parts}
            if split:
                for i, pg in enumerate(pages):
                    if pg not in found:
                        parts.append(dict(page=pg, box=None, quality="page", begin=i / len(pages)))
        if not parts:
            parts = [
                dict(page=n, box=None, quality="page", begin=i / len(pages))
                for i, n in enumerate(pages)
            ]
        if not parts:
            continue
        parts.sort(key=lambda x: (x["page"], x["begin"]))
        if len(parts) > 1 and rec["kind"] not in ("paragraph", "reference"):
            parts = parts[:1]
        starts = [0.0]
        for i, p in enumerate(parts[1:], 1):
            start = p["begin"]
            if not starts[-1] < start < 1:
                start = starts[-1] + (1 - starts[-1]) / (len(parts) - i + 1)
            starts.append(start)
        for i, p in enumerate(parts):
            p.update(
                id=key,
                kind=rec["kind"],
                order=order,
                start=round(starts[i], 6),
                end=round((starts + [1])[i + 1], 6),
            )
            override = rec.get("lane")
            if p.get("quality") == "rect":
                override = p.get("lane") or override
            if override and override not in ("left", "right", "full"):
                raise ValueError(f"{key}: lane must be left, right or full")
            if p["box"]:
                p["lane"] = override or pdf.lane(p["page"], p["box"])
            elif override:
                p["lane"] = override
            all_items.append(p)
    pages_out = []
    for pg, page in enumerate(pdf.pages, 1):
        entries = [p for p in all_items if p["page"] == pg]
        # Missing geometric evidence stays page-level. Interpolate consecutive unknown blocks
        # between their neighbours when possible, preserving order and leaving real anchors intact.
        by_order = sorted(entries, key=lambda p: p["order"])
        i = 0
        while i < len(by_order):
            if by_order[i]["box"]:
                i += 1
                continue
            start = i
            while i < len(by_order) and not by_order[i]["box"]:
                i += 1
            prev = by_order[start - 1] if start else None
            nxt = by_order[i] if i < len(by_order) else None
            lane = (prev or nxt or {}).get("lane", "full")
            y0 = prev["box"][1] if prev else 0.035
            y1 = nxt["box"][1] if nxt and nxt.get("lane") == lane else 0.96
            if y1 <= y0:
                y1 = min(0.985, y0 + 0.05)
            for j, item in enumerate(by_order[start:i], 1):
                y = y0 + (y1 - y0) * j / (i - start + 1)
                left, right = (
                    (0.095, 0.48)
                    if lane == "left"
                    else ((0.515, 0.91) if lane == "right" else (0.09, 0.91))
                )
                item["box"] = [left, y, right, min(0.99, y + 0.012)]
                item["lane"] = item.get("lane") or lane
        serialized = []
        for item in by_order:
            serialized.append(
                {
                    **{k: item[k] for k in ("id", "kind", "lane", "quality", "start", "end")},
                    "box": [round(v, 5) for v in item["box"]],
                }
            )
        pages_out.append(
            dict(
                w=round(page["width"], 3),
                h=round(page["height"], 3),
                items=serialized,
                alignment=paper_guides(document[pg - 1], serialized),
            )
        )
    return pages_out
