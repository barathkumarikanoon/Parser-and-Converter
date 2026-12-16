import logging
import re

LOGGER = logging.getLogger(__name__)

TABLE_LABELS = ("table", "borderless_table")
NOTE_LABELS = (None, "footnote")
LEADING_MARKER_RE = re.compile(r"^\(?(\d{1,3}|[*†‡]{1,3})\)?(?:[.\s]|$)")
DOTTED_CLAUSE_RE = re.compile(r"^\d+\.\d+")


def is_table_label(label):
    return isinstance(label, tuple) and label[0] in TABLE_LABELS


def marker_key(value):
    if value.isdecimal():
        return str(int(value))
    return value


def parse_bbox(value):
    try:
        return tuple(map(float, value.split(",")))
    except (AttributeError, ValueError):
        return None


def scan_lines(tb):
    lines = []
    for textline in tb.tbox.findall(".//textline"):
        text = ""
        runs = []
        run = None
        for ch in textline.findall(".//text"):
            raw = ch.text or ""
            if not raw:
                continue
            bbox = parse_bbox(ch.attrib.get("bbox"))
            if bbox is not None and bbox in tb.footnotes_superscript:
                if run is None:
                    run = {"value": "", "bboxes": [], "leading": not text.strip()}
                    runs.append(run)
                run["value"] += tb.footnotes_superscript[bbox]
                run["bboxes"].append(bbox)
            else:
                run = None
            text += raw
        lines.append((text.replace("\n", " ").strip(), runs))
    return lines


def noted_numbers(tb, outside_table):
    keys = set()
    for text, runs in scan_lines(tb):
        for run in runs:
            if run["leading"]:
                keys.add(marker_key(run["value"]))
        if outside_table and not DOTTED_CLAUSE_RE.match(text):
            match = LEADING_MARKER_RE.match(text)
            if match:
                keys.add(marker_key(match.group(1)))
    return keys


def collect_notes(page, protected_tbs):
    notes = []
    for tb, label in page.all_tbs.items():
        if tb in protected_tbs:
            continue
        if label in NOTE_LABELS:
            outside_table = True
        elif is_table_label(label):
            outside_table = False
        else:
            continue
        keys = noted_numbers(tb, outside_table)
        if keys:
            notes.append((tb, keys))
    return notes


def drop_unsupported_table_markers(page, protected_tbs=None):
    if protected_tbs is None:
        protected_tbs = set()

    marked = [tb for tb, label in page.all_tbs.items()
              if tb.footnotes_superscript and is_table_label(label)]
    if not marked:
        return 0

    notes = collect_notes(page, protected_tbs)
    dropped = 0

    for tb in marked:
        for text, runs in scan_lines(tb):
            for run in runs:
                key = marker_key(run["value"])
                supported = any(
                    key in keys and other is not tb and other.coords[3] <= tb.coords[3]
                    for other, keys in notes
                )
                if supported:
                    continue
                for bbox in run["bboxes"]:
                    tb.footnotes_superscript.pop(bbox, None)
                dropped += 1
                LOGGER.debug("Page %s: table marker %s has no note below it, kept as plain text",
                             page.pg_num, key)

    return dropped
