IMAGE_BODY_RATIO = 0.4
TEXT_INSIDE_RATIO = 0.5
EDGE_ZONE_RATIO = 0.15
BLOCK_GAP_HEIGHTS = 2.0
MIN_BODY_LINES = 3
SCANNED_PAGE_SHARE = 0.8

OVERLAY = "overlay"
STRIPS = "strips"


def box_area(box):
    return max(box[2] - box[0], 0.0) * max(box[3] - box[1], 0.0)


def vertical_blocks(lines):
    heights = sorted(line[3] - line[1] for line in lines)
    gap_limit = BLOCK_GAP_HEIGHTS * heights[len(heights) // 2]
    ordered = sorted(lines, key=lambda line: line[1])
    blocks = [[ordered[0]]]
    reach = ordered[0][3]
    for line in ordered[1:]:
        if line[1] - reach > gap_limit:
            blocks.append([line])
            reach = line[3]
        else:
            blocks[-1].append(line)
            reach = max(reach, line[3])
    return blocks


def body_line_count(lines, image_box):
    zone = EDGE_ZONE_RATIO * (image_box[3] - image_box[1])
    count = 0
    for block in vertical_blocks(lines):
        low = min(line[1] for line in block)
        high = max(line[3] for line in block)
        if high <= image_box[1] + zone or low >= image_box[3] - zone:
            continue
        count += len(block)
    return count


def classify_image_page(page_box, image_box, lines):
    page_area = box_area(page_box)
    image_area = box_area(image_box)
    if page_area <= 0 or image_area / page_area < IMAGE_BODY_RATIO:
        return None
    weighted = [line for line in lines if line[4] > 0]
    total = sum(line[4] for line in weighted)
    if not total:
        return None
    inside = sum(
        line[4] for line in weighted
        if image_box[0] <= (line[0] + line[2]) / 2 <= image_box[2]
        and image_box[1] <= (line[1] + line[3]) / 2 <= image_box[3]
    )
    if inside / total < TEXT_INSIDE_RATIO:
        return STRIPS
    if body_line_count(weighted, image_box) < MIN_BODY_LINES:
        return STRIPS
    return OVERLAY


def covered_height(page_box, image_boxes):
    covered = 0.0
    reach = page_box[1]
    for box in sorted(image_boxes, key=lambda box: box[1]):
        low = max(box[1], reach)
        high = min(box[3], page_box[3])
        if high > low:
            covered += high - low
            reach = high
    return covered


def text_lines_on_images(page_box, image_boxes, lines):
    zone = EDGE_ZONE_RATIO * (page_box[3] - page_box[1])
    count = 0
    for x0, y0, x1, y1, chars in lines:
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        if (chars and page_box[1] + zone < y < page_box[3] - zone
                and any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for box in image_boxes)):
            count += 1
    return count


def is_image_page(page_box, image_boxes, lines):
    page_height = page_box[3] - page_box[1]
    return (covered_height(page_box, image_boxes) >= IMAGE_BODY_RATIO * page_height
            and text_lines_on_images(page_box, image_boxes, lines) < MIN_BODY_LINES)


def most_pages_are_images(results):
    return bool(results) and sum(results) >= SCANNED_PAGE_SHARE * len(results)
