"""Report MCP server.

Exposes two tools:
  - generate_pdf : produce a ReportLab PDF from analysis results
  - generate_pptx: produce a 6-slide PPTX from analysis results

Run as a subprocess via PythonStdioTransport.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

_BACKEND = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_BACKEND))

# stdout is the JSON-RPC channel — redirect all logging to stderr.
import logging
import structlog
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))

from fastmcp import FastMCP

mcp = FastMCP("report")


def _make_content(data: dict):
    from src.mcp_servers.report.pdf_builder import ReportContent

    return ReportContent(
        title=data.get("title", "Video Analysis Report"),
        video_filename=data.get("video_filename", "unknown.mp4"),
        duration_s=float(data.get("duration_s", 0.0)),
        summary=data.get("summary", ""),
        transcript=data.get("transcript", ""),
        segments=data.get("segments", []),
        speaker_turns=data.get("speaker_turns", []),
        detected_objects=data.get("detected_objects", []),
        frame_captions=data.get("frame_captions", []),
        ocr_text_blocks=data.get("ocr_text_blocks", []),
        graph_detections=data.get("graph_detections", []),
        metadata=data.get("metadata", {}),
    )


@mcp.tool()
async def generate_pdf(
    report_data: dict,
    output_path: str,
) -> dict:
    """Generate a PDF report from video analysis results.

    Args:
        report_data: dict containing analysis fields — title, video_filename,
            duration_s, summary, transcript, segments, speaker_turns,
            detected_objects, frame_captions, ocr_text_blocks,
            graph_detections, metadata.
        output_path: Absolute path for the output PDF file.

    Returns:
        dict with keys: output_path, size_bytes, success.
    """
    from src.mcp_servers.report.pdf_builder import build_pdf

    content = _make_content(report_data)

    def _run() -> Path:
        return build_pdf(content, output_path)

    out = await asyncio.to_thread(_run)
    return {
        "output_path": str(out),
        "size_bytes": out.stat().st_size,
        "success": True,
    }


@mcp.tool()
async def generate_pptx(
    report_data: dict,
    output_path: str,
) -> dict:
    """Generate a 6-slide PPTX presentation from video analysis results.

    Args:
        report_data: Same structure as generate_pdf.
        output_path: Absolute path for the output PPTX file.

    Returns:
        dict with keys: output_path, size_bytes, success.
    """
    from src.mcp_servers.report.pptx_builder import build_pptx

    content = _make_content(report_data)

    def _run() -> Path:
        return build_pptx(content, output_path)

    out = await asyncio.to_thread(_run)
    return {
        "output_path": str(out),
        "size_bytes": out.stat().st_size,
        "success": True,
    }


if __name__ == "__main__":
    mcp.run()
