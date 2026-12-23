import logging
import unicodedata
from difflib import SequenceMatcher
from statistics import median

LOGGER = logging.getLogger(__name__)

REPEAT_SHARE = 0.25
FOLLOW_PAGES = 1
ROW_MATCH = 0.5
UNWRAPPED_BLOCK_SHARE = 0.1


def squash(text):
    return "".join(ch for ch in text.casefold() if unicodedata.category(ch)[0] in "LNM")


def shape(text):
    return "".join("0" if ch.isdigit() else ch.casefold() for ch in text if not ch.isspace())


def parse_bbox(value):
    try:
        return tuple(map(float, value.split(",")))
    except (AttributeError, ValueError):
        return None


def collect_rows(all_pgs):
    rows = []
    for page_num, page in all_pgs.items():
        for tb in page.all_tbs:
            for textline in tb.tbox.findall(".//textline"):
                bbox = parse_bbox(textline.attrib.get("bbox"))
                if bbox is None:
                    continue
                raw = "".join(t.text or "" for t in textline.findall(".//text"))
                key = squash(raw)
                if not key:
                    continue
                rows.append({"page": page_num, "tb": tb, "key": key, "shape": shape(raw),
                             "x0": bbox[0], "y0": bbox[1], "y1": bbox[3]})
    rows.sort(key=lambda r: (r["page"], -r["y0"], r["x0"]))
    return rows


def label_of(all_pgs, row):
    return all_pgs[row["page"]].all_tbs[row["tb"]]


def same_line(a, b):
    if a["page"] != b["page"]:
        return False
    overlap = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    shorter = min(a["y1"] - a["y0"], b["y1"] - b["y0"])
    return overlap > 0.5 * shorter


class HeaderTemplate:

    def __init__(self, keys, closing_shape):
        self.keys = keys
        self.text = "".join(keys)
        self.floor = median(len(k) for k in keys) / 2
        self.closing_shape = closing_shape
        self.closing_key = keys[-1]
        self.closing = self.matcher(keys[-1])
        self.entries = []
        offset = 0
        for key in keys:
            self.entries.append((offset, len(key), self.matcher(key)))
            offset += len(key)

    def matcher(self, key):
        matcher = SequenceMatcher(None, autojunk=False)
        matcher.set_seq2(key)
        return matcher

    def alike(self, matcher, key):
        matcher.set_seq1(key)
        return (matcher.real_quick_ratio() > ROW_MATCH
                and matcher.quick_ratio() > ROW_MATCH
                and matcher.ratio() > ROW_MATCH)

    def locate(self, key):
        if len(key) < self.floor:
            return None
        position = self.text.find(key)
        if position >= 0:
            return position, len(key)
        for offset, length, matcher in self.entries:
            if self.alike(matcher, key):
                return offset, length
        return None

    def is_closing(self, row):
        if row["shape"] == self.closing_shape:
            return True
        return len(self.closing_key) >= self.floor and self.alike(self.closing, row["key"])


def best_chain(items):
    scores = []
    links = []
    for j, (_, position_j, length_j) in enumerate(items):
        score, link = length_j, None
        for i in range(j):
            _, position_i, length_i = items[i]
            if position_i + length_i <= position_j and scores[i] + length_j > score:
                score, link = scores[i] + length_j, i
        scores.append(score)
        links.append(link)
    chain = []
    j = max(range(len(items)), key=scores.__getitem__)
    while j is not None:
        chain.append(items[j])
        j = links[j]
    chain.reverse()
    return chain


def find_closing(all_pgs, rows, after, template):
    last_page = rows[after]["page"]
    for k in range(after, len(rows)):
        if rows[k]["page"] > last_page + FOLLOW_PAGES:
            return None
        if label_of(all_pgs, rows[k]) is None and template.is_closing(rows[k]):
            return k
    return None


def inner_gap(rows, start, end):
    gaps = [rows[k]["y0"] - rows[k + 1]["y1"] for k in range(start, end)
            if rows[k]["page"] == rows[k + 1]["page"]]
    return max(gaps, default=0.0)


def extend_upwards(all_pgs, rows, first, floor, allowed_gap):
    start = first
    while start - 1 > floor:
        above, below = rows[start - 1], rows[start]
        if above["page"] != below["page"] or label_of(all_pgs, above) is not None:
            break
        if above["y0"] - below["y1"] > allowed_gap:
            break
        start -= 1
    return start


def mark_repeated_pre_header(all_pgs, table_unwrapped=False):
    rows = collect_rows(all_pgs)
    header = [i for i, r in enumerate(rows) if label_of(all_pgs, r) == "pre_header"]
    if not header:
        return 0

    last_header = header[-1]
    template = HeaderTemplate([rows[i]["key"] for i in header], rows[last_header]["shape"])

    found = {}
    for i in range(last_header + 1, len(rows)):
        if label_of(all_pgs, rows[i]) is None:
            hit = template.locate(rows[i]["key"])
            if hit is not None:
                found[i] = hit
    anchors = sorted(found)

    marked = 0
    position = 0
    while position < len(anchors):
        end = find_closing(all_pgs, rows, anchors[position], template)
        if end is None:
            position += 1
            continue

        inside = [a for a in anchors[position:] if a <= end]
        chain = best_chain([(a, found[a][0], found[a][1]) for a in inside])
        recovered = sum(length for _, _, length in chain)
        if recovered < REPEAT_SHARE * len(template.text):
            position += 1
            continue

        while end + 1 < len(rows) and same_line(rows[end], rows[end + 1]):
            end += 1

        first_row = chain[0][0]
        start = extend_upwards(all_pgs, rows, first_row, last_header, inner_gap(rows, first_row, end))
        block = sum(len(row["key"]) for row in rows[start:end + 1])
        if table_unwrapped and recovered < UNWRAPPED_BLOCK_SHARE * block:
            position += 1
            continue

        seen = set()
        for i in range(start, end + 1):
            row = rows[i]
            key = (row["page"], id(row["tb"]))
            if key in seen:
                continue
            seen.add(key)
            page = all_pgs[row["page"]]
            if page.all_tbs[row["tb"]] is None:
                page.all_tbs[row["tb"]] = "pre_header"
                marked += 1

        LOGGER.info("Repeated header marked as pre_header: pages %s-%s, %d textboxes",
                    rows[start]["page"], rows[end]["page"], len(seen))

        while position < len(anchors) and anchors[position] <= end:
            position += 1

    return marked
