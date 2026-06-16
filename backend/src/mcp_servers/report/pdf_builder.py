"""ReportLab PDF builder for video analysis reports."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ReportContent:
    title: str
    video_filename: str
    duration_s: float
    summary: str
    transcript: str
    segments: list[dict] = field(default_factory=list)
    speaker_turns: list[dict] = field(default_factory=list)
    detected_objects: list[dict] = field(default_factory=list)    # {label, confidence, timestamp_s}
    frame_captions: list[dict] = field(default_factory=list)      # {caption, timestamp_s}
    ocr_text_blocks: list[dict] = field(default_factory=list)     # {text, timestamp_s}
    graph_detections: list[dict] = field(default_factory=list)    # {chart_type, description, timestamp_s}
    metadata: dict[str, Any] = field(default_factory=dict)


# ── Color palette ─────────────────────────────────────────────────────────────
_DARK_BLUE = (0.10, 0.20, 0.40)
_LIGHT_BLUE = (0.20, 0.47, 0.72)
_ACCENT = (0.95, 0.60, 0.10)
_LIGHT_GRAY = (0.94, 0.94, 0.94)
_TEXT = (0.15, 0.15, 0.15)


def build_pdf(content: ReportContent, output_path: str | Path) -> Path:
    """Generate a ReportLab PDF report and return the output path."""
    from reportlab.lib import colors  # type: ignore[import]
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
        KeepTogether,
    )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()

    # Custom styles
    h1 = ParagraphStyle(
        "h1",
        parent=styles["Heading1"],
        fontSize=22,
        textColor=colors.Color(*_DARK_BLUE),
        spaceAfter=6,
    )
    h2 = ParagraphStyle(
        "h2",
        parent=styles["Heading2"],
        fontSize=14,
        textColor=colors.Color(*_LIGHT_BLUE),
        spaceBefore=14,
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "body",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.Color(*_TEXT),
        leading=14,
    )
    caption_style = ParagraphStyle(
        "caption",
        parent=body,
        fontSize=9,
        textColor=colors.Color(0.4, 0.4, 0.4),
        fontName="Helvetica-Oblique",
    )

    def hr() -> HRFlowable:
        return HRFlowable(width="100%", thickness=1, color=colors.Color(*_LIGHT_BLUE))

    def section(title: str) -> list:
        return [Spacer(1, 0.3 * cm), Paragraph(title, h2), hr(), Spacer(1, 0.2 * cm)]

    story = []

    # ── Title block ──────────────────────────────────────────────────────────
    story.append(Paragraph(content.title, h1))
    story.append(Paragraph(
        f"File: <b>{content.video_filename}</b> &nbsp;|&nbsp; "
        f"Duration: <b>{content.duration_s:.1f}s</b>",
        caption_style,
    ))
    story.append(Spacer(1, 0.4 * cm))
    story.append(hr())

    # ── Summary ──────────────────────────────────────────────────────────────
    story += section("Executive Summary")
    story.append(Paragraph(content.summary or "No summary available.", body))

    # ── Transcript ───────────────────────────────────────────────────────────
    story += section("Full Transcript")
    if content.transcript:
        # Show first 3000 chars to keep PDF manageable; note truncation
        text = content.transcript
        if len(text) > 3000:
            text = text[:3000] + " … [truncated]"
        story.append(Paragraph(text, body))
    else:
        story.append(Paragraph("No transcript available.", body))

    # ── Speaker turns ────────────────────────────────────────────────────────
    if content.speaker_turns:
        story += section("Speaker Turns")
        table_data = [["Speaker", "Start (s)", "End (s)", "Text"]]
        for t in content.speaker_turns[:30]:
            table_data.append([
                t.get("speaker", ""),
                f"{t.get('start', 0):.1f}",
                f"{t.get('end', 0):.1f}",
                Paragraph(t.get("text", "")[:120], body),
            ])
        tbl = Table(table_data, colWidths=[3 * cm, 2 * cm, 2 * cm, 10 * cm])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.Color(*_LIGHT_BLUE)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.Color(*_LIGHT_GRAY), colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.Color(0.7, 0.7, 0.7)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(tbl)

    # ── Detected objects ─────────────────────────────────────────────────────
    if content.detected_objects:
        story += section("Detected Objects")
        # Aggregate by label
        counts: dict[str, int] = {}
        for obj in content.detected_objects:
            lbl = obj.get("label", "unknown")
            counts[lbl] = counts.get(lbl, 0) + 1
        table_data = [["Object", "Occurrences"]] + [
            [lbl, str(cnt)] for lbl, cnt in sorted(counts.items(), key=lambda x: -x[1])
        ]
        tbl = Table(table_data, colWidths=[10 * cm, 5 * cm])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.Color(*_LIGHT_BLUE)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.Color(*_LIGHT_GRAY), colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.Color(0.7, 0.7, 0.7)),
        ]))
        story.append(tbl)

    # ── Frame captions ───────────────────────────────────────────────────────
    if content.frame_captions:
        story += section("Frame Captions")
        for cap in content.frame_captions[:15]:
            ts = cap.get("timestamp_s", 0)
            txt = cap.get("caption", "")
            story.append(KeepTogether([
                Paragraph(f"<b>t={ts:.1f}s:</b> {txt}", body),
                Spacer(1, 0.15 * cm),
            ]))

    # ── OCR text ─────────────────────────────────────────────────────────────
    if content.ocr_text_blocks:
        story += section("On-screen Text (OCR)")
        seen: set[str] = set()
        for blk in content.ocr_text_blocks:
            txt = blk.get("text", "").strip()
            if txt and txt not in seen:
                seen.add(txt)
                ts = blk.get("timestamp_s", 0)
                story.append(Paragraph(f"<b>t={ts:.1f}s:</b> {txt}", body))

    # ── Graph detections ─────────────────────────────────────────────────────
    if content.graph_detections:
        story += section("Detected Charts & Graphs")
        for gd in content.graph_detections[:10]:
            story.append(Paragraph(
                f"<b>{gd.get('chart_type', '?').title()}</b> "
                f"(confidence {gd.get('confidence', 0):.0%}) at "
                f"t={gd.get('timestamp_s', 0):.1f}s — {gd.get('description', '')}",
                body,
            ))

    doc.build(story)
    return out
