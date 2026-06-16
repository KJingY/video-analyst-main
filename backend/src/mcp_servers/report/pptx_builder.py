"""python-pptx builder for 6-slide video analysis presentations."""
from __future__ import annotations

from pathlib import Path

from src.mcp_servers.report.pdf_builder import ReportContent


# Slide layout indices in the default Blank theme
_LAYOUT_TITLE = 0       # Title Slide
_LAYOUT_TITLE_BODY = 1  # Title and Content
_LAYOUT_BLANK = 6       # Blank


def build_pptx(content: ReportContent, output_path: str | Path) -> Path:
    """Generate a 6-slide PPTX presentation and return the output path."""
    from pptx import Presentation  # type: ignore[import]
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    # Widescreen 16:9
    prs.slide_width = Inches(13.33)
    prs.slide_height = Inches(7.5)

    _slide_1_title(prs, content)
    _slide_2_overview(prs, content)
    _slide_3_summary(prs, content)
    _slide_4_objects(prs, content)
    _slide_5_visual(prs, content)
    _slide_6_conclusion(prs, content)

    prs.save(str(out))
    return out


# ── Helpers ───────────────────────────────────────────────────────────────────

def _add_slide(prs, layout_idx: int = _LAYOUT_BLANK):
    from pptx.util import Inches, Pt  # type: ignore[import]
    from pptx.dml.color import RGBColor

    layout = prs.slide_layouts[min(layout_idx, len(prs.slide_layouts) - 1)]
    return prs.slides.add_slide(layout)


def _set_bg(slide, r: int, g: int, b: int) -> None:
    """Fill slide background with a solid color."""
    from pptx.dml.color import RGBColor  # type: ignore[import]
    from pptx.oxml.ns import qn
    import lxml.etree as etree

    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(r, g, b)


def _text_box(slide, text: str, left, top, width, height, *, font_size=18,
               bold=False, color=(255, 255, 255), wrap=True):
    from pptx.util import Pt  # type: ignore[import]
    from pptx.dml.color import RGBColor

    txb = slide.shapes.add_textbox(left, top, width, height)
    tf = txb.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*color)
    return txb


def _bullet_box(slide, items: list[str], left, top, width, height, *,
                font_size=14, color=(30, 30, 30)):
    from pptx.util import Pt  # type: ignore[import]
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn

    txb = slide.shapes.add_textbox(left, top, width, height)
    tf = txb.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = f"•  {item}"
        p.font.size = Pt(font_size)
        p.font.color.rgb = RGBColor(*color)
        p.space_after = Pt(4)


# ── Slides ────────────────────────────────────────────────────────────────────

def _slide_1_title(prs, c: ReportContent) -> None:
    from pptx.util import Inches, Pt  # type: ignore[import]
    from pptx.dml.color import RGBColor

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 26, 51, 102)  # dark navy

    W, H = Inches(13.33), Inches(7.5)

    # Title
    _text_box(slide, c.title, Inches(1), Inches(2.5), Inches(11.33), Inches(1.5),
              font_size=40, bold=True, color=(255, 255, 255))
    # Subtitle
    _text_box(slide, f"Video: {c.video_filename}", Inches(1), Inches(4.2), Inches(11.33), Inches(0.8),
              font_size=20, color=(180, 200, 240))
    _text_box(slide, f"Duration: {c.duration_s:.1f}s", Inches(1), Inches(5.0), Inches(6), Inches(0.6),
              font_size=16, color=(180, 200, 240))


def _slide_2_overview(prs, c: ReportContent) -> None:
    from pptx.util import Inches  # type: ignore[import]

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 245, 245, 248)

    _text_box(slide, "Video Overview", Inches(0.5), Inches(0.3), Inches(12), Inches(0.8),
              font_size=28, bold=True, color=(26, 51, 102))

    stats = [
        f"Duration: {c.duration_s:.1f} seconds",
        f"Frames analysed: {len(c.frame_captions)}",
        f"Transcript segments: {len(c.segments)}",
        f"Detected object types: {len({o.get('label') for o in c.detected_objects})}",
        f"OCR text blocks: {len(c.ocr_text_blocks)}",
        f"Charts/graphs detected: {len(c.graph_detections)}",
    ]
    _bullet_box(slide, stats, Inches(0.8), Inches(1.4), Inches(11.5), Inches(5.5),
                font_size=16, color=(30, 30, 30))


def _slide_3_summary(prs, c: ReportContent) -> None:
    from pptx.util import Inches  # type: ignore[import]

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 240, 245, 255)

    _text_box(slide, "Transcript Summary", Inches(0.5), Inches(0.3), Inches(12), Inches(0.8),
              font_size=28, bold=True, color=(26, 51, 102))

    summary = c.summary or "No summary available."
    if len(summary) > 600:
        summary = summary[:600] + " …"
    _text_box(slide, summary, Inches(0.8), Inches(1.3), Inches(11.5), Inches(5.5),
              font_size=14, color=(30, 30, 30))


def _slide_4_objects(prs, c: ReportContent) -> None:
    from pptx.util import Inches  # type: ignore[import]

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 26, 51, 102)

    _text_box(slide, "Key Visual Findings", Inches(0.5), Inches(0.3), Inches(12), Inches(0.8),
              font_size=28, bold=True, color=(255, 255, 255))

    # Aggregate objects by label
    counts: dict[str, int] = {}
    for obj in c.detected_objects:
        lbl = obj.get("label", "unknown")
        counts[lbl] = counts.get(lbl, 0) + 1
    top = sorted(counts.items(), key=lambda x: -x[1])[:10]
    items = [f"{lbl}: {cnt} occurrence{'s' if cnt != 1 else ''}" for lbl, cnt in top]
    if not items:
        items = ["No objects detected (ultralytics not installed or no detections)"]

    _bullet_box(slide, items, Inches(0.8), Inches(1.4), Inches(11.5), Inches(5.5),
                font_size=15, color=(220, 230, 255))


def _slide_5_visual(prs, c: ReportContent) -> None:
    from pptx.util import Inches  # type: ignore[import]

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 245, 248, 245)

    _text_box(slide, "Frame Analysis", Inches(0.5), Inches(0.3), Inches(12), Inches(0.8),
              font_size=28, bold=True, color=(26, 51, 102))

    captions = [
        f"t={cap.get('timestamp_s', 0):.1f}s: {cap.get('caption', '')}"
        for cap in c.frame_captions[:6]
    ]
    if not captions:
        captions = ["No captions generated (transformers not installed)"]
    _bullet_box(slide, captions, Inches(0.8), Inches(1.3), Inches(11.5), Inches(3.0),
                font_size=13, color=(30, 30, 30))

    # OCR highlights
    seen: set[str] = set()
    ocr_items = []
    for blk in c.ocr_text_blocks:
        txt = blk.get("text", "").strip()
        if txt and txt not in seen and len(ocr_items) < 4:
            seen.add(txt)
            ocr_items.append(f"t={blk.get('timestamp_s', 0):.1f}s: \"{txt}\"")

    if ocr_items:
        _text_box(slide, "On-screen Text:", Inches(0.8), Inches(4.5), Inches(11.5), Inches(0.5),
                  font_size=14, bold=True, color=(26, 51, 102))
        _bullet_box(slide, ocr_items, Inches(0.8), Inches(5.0), Inches(11.5), Inches(2.0),
                    font_size=12, color=(30, 30, 30))


def _slide_6_conclusion(prs, c: ReportContent) -> None:
    from pptx.util import Inches  # type: ignore[import]

    slide = _add_slide(prs, _LAYOUT_BLANK)
    _set_bg(slide, 51, 51, 80)

    _text_box(slide, "Conclusion", Inches(0.5), Inches(0.3), Inches(12), Inches(0.8),
              font_size=28, bold=True, color=(255, 255, 255))

    bullets = []
    if c.summary:
        first = c.summary.split(".")[0] + "."
        bullets.append(first)
    if counts := {o.get("label") for o in c.detected_objects}:
        bullets.append(f"{len(counts)} distinct object type(s) detected throughout the video.")
    if c.graph_detections:
        chart_types = {g.get("chart_type") for g in c.graph_detections}
        bullets.append(f"Visual data: {', '.join(chart_types)} detected.")
    if not bullets:
        bullets = ["Analysis complete. Review individual sections for details."]

    _bullet_box(slide, bullets, Inches(0.8), Inches(1.4), Inches(11.5), Inches(5.0),
                font_size=16, color=(200, 210, 255))
