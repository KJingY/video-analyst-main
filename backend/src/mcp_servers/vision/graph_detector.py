"""OpenCV heuristic detector for data visualizations in video frames.

Detects common chart types (bar, line, pie) without any ML model —
relies on color region analysis, line counting, and contour geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class GraphDetection:
    chart_type: str           # "bar", "line", "pie", "table", "unknown"
    confidence: float         # 0.0 – 1.0
    bounding_box: tuple[int, int, int, int]  # x, y, w, h in pixels
    description: str


def detect_graphs(image_path: str | Path) -> list[GraphDetection]:
    """Scan a single frame and return any detected chart/graph regions."""
    import cv2  # type: ignore[import]
    import numpy as np

    img = cv2.imread(str(image_path))
    if img is None:
        return []

    results: list[GraphDetection] = []
    h, w = img.shape[:2]

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 220, 255, cv2.THRESH_BINARY_INV)

    # ── Bar chart heuristic ────────────────────────────────────────────────
    # Bar charts have many vertical rectangles of similar width.
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, h // 6))
    v_closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, v_kernel)
    cnts_v, _ = cv2.findContours(v_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    bar_rects = [
        cv2.boundingRect(c) for c in cnts_v
        if _is_bar_shape(cv2.boundingRect(c), h)
    ]
    if len(bar_rects) >= 3:
        bbox = _union_bbox(bar_rects)
        results.append(GraphDetection(
            chart_type="bar",
            confidence=min(0.5 + len(bar_rects) * 0.05, 0.9),
            bounding_box=bbox,
            description=f"Bar chart with ~{len(bar_rects)} bars detected",
        ))

    # ── Line chart heuristic ───────────────────────────────────────────────
    # Line charts have many short diagonal edges.
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, 3.14159 / 180, 40, minLineLength=40, maxLineGap=10)
    if lines is not None:
        diagonal = [ln for ln in lines if _is_diagonal(ln[0])]
        if len(diagonal) >= 5:
            pts = [ln[0] for ln in diagonal]
            x1 = min(p[0] for p in pts)
            y1 = min(p[1] for p in pts)
            x2 = max(p[2] for p in pts)
            y2 = max(p[3] for p in pts)
            results.append(GraphDetection(
                chart_type="line",
                confidence=min(0.4 + len(diagonal) * 0.03, 0.85),
                bounding_box=(x1, y1, x2 - x1, y2 - y1),
                description=f"Line chart with ~{len(diagonal)} segments",
            ))

    # ── Pie chart heuristic ────────────────────────────────────────────────
    # param2 raised (30 → 45) so only circles with strong edge support qualify,
    # then a colour-variety gate: a real pie/donut has several distinct hues
    # (the slices). A plain circle — a face, logo, ball, the sun — does not, so
    # it is rejected. This removes the bulk of false "pie" detections.
    circles = cv2.HoughCircles(
        gray, cv2.HOUGH_GRADIENT, dp=1.2,
        minDist=h // 4, param1=50, param2=45,
        minRadius=h // 8, maxRadius=h // 2,
    )
    if circles is not None:
        cx, cy, r = circles[0][0]
        hues = _distinct_hues(img, int(cx), int(cy), int(r))
        if hues >= 3:
            results.append(GraphDetection(
                chart_type="pie",
                confidence=min(0.55 + hues * 0.05, 0.85),
                bounding_box=(int(cx - r), int(cy - r), int(2 * r), int(2 * r)),
                description=f"Pie/donut chart (~{hues} colour segments)",
            ))

    # ── Table heuristic ───────────────────────────────────────────────────
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (w // 6, 2))
    h_closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, h_kernel)
    h_lines, _ = cv2.findContours(h_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_line_rects = [cv2.boundingRect(c) for c in h_lines if cv2.boundingRect(c)[2] > w // 4]
    if len(h_line_rects) >= 4:
        bbox = _union_bbox(h_line_rects)
        results.append(GraphDetection(
            chart_type="table",
            confidence=min(0.45 + len(h_line_rects) * 0.04, 0.85),
            bounding_box=bbox,
            description=f"Table with ~{len(h_line_rects)} horizontal rules",
        ))

    # Deduplicate: if bar and line overlap heavily, keep bar
    if results:
        results = _deduplicate(results)

    return results


def _distinct_hues(img, cx: int, cy: int, r: int, min_saturation: int = 60) -> int:
    """Count distinct, saturated hue bands inside the circle at (cx, cy, r).

    A pie/donut chart's slices give several well-populated hue bins; a flat or
    monochrome circle gives one or none. Returns the number of hue bins (out of
    18) that hold at least 5% of the colourful pixels in the region.
    """
    import cv2  # type: ignore[import]
    import numpy as np

    y1, y2 = max(0, cy - r), min(img.shape[0], cy + r)
    x1, x2 = max(0, cx - r), min(img.shape[1], cx + r)
    roi = img[y1:y2, x1:x2]
    if roi.size == 0:
        return 0

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    sat_mask = hsv[:, :, 1] > min_saturation
    colourful = int(sat_mask.sum())
    # Need a reasonable amount of saturated colour — greyscale circles fail here.
    if colourful < roi.shape[0] * roi.shape[1] * 0.10:
        return 0

    hist = cv2.calcHist([hsv], [0], sat_mask.astype("uint8"), [18], [0, 180]).flatten()
    return int((hist > colourful * 0.05).sum())


def _is_bar_shape(rect: tuple[int, int, int, int], img_h: int) -> bool:
    x, y, w, h = rect
    return w < 80 and h > img_h // 8 and h / (w + 1) > 1.5


def _is_diagonal(line: tuple[int, int, int, int]) -> bool:
    x1, y1, x2, y2 = line
    dx, dy = abs(x2 - x1), abs(y2 - y1)
    return dx > 5 and dy > 5  # not purely horizontal or vertical


def _union_bbox(
    rects: list[tuple[int, int, int, int]],
) -> tuple[int, int, int, int]:
    x1 = min(r[0] for r in rects)
    y1 = min(r[1] for r in rects)
    x2 = max(r[0] + r[2] for r in rects)
    y2 = max(r[1] + r[3] for r in rects)
    return (x1, y1, x2 - x1, y2 - y1)


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    inter_w = max(0, min(ax2, bx2) - max(ax1, bx1))
    inter_h = max(0, min(ay2, by2) - max(ay1, by1))
    inter = inter_w * inter_h
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _deduplicate(detections: list[GraphDetection]) -> list[GraphDetection]:
    keep: list[GraphDetection] = []
    for det in sorted(detections, key=lambda d: -d.confidence):
        if all(_iou(det.bounding_box, k.bounding_box) < 0.5 for k in keep):
            keep.append(det)
    return keep
