"""Report Agent.

Handles: GENERATE_REPORT intent.

Loads prior analysis results from DB (transcription + vision), then calls
the report MCP server to produce PDF and/or PPTX output.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog

from src.agents.base import BaseAgent
from src.agents.events import AgentEvent, AgentKind

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.repositories.video_repo import VideoRepository
    from src.mcp_servers.registry import MCPRegistry

log = structlog.get_logger(__name__)


class ReportAgent(BaseAgent):
    kind = AgentKind.REPORT

    def __init__(
        self,
        registry: "MCPRegistry",
        settings: "Settings",
        videos: "VideoRepository",
    ) -> None:
        super().__init__(registry)
        self._settings = settings
        self._videos = videos

    async def run(  # type: ignore[override]
        self,
        *,
        video_id: str,
        video_path: str,
        formats: list[str] | None = None,
        **_: Any,
    ) -> AsyncIterator[AgentEvent]:
        self._tools_called = []
        formats = formats or ["pdf", "pptx"]

        # ── Load prior analysis results ────────────────────────────────────────
        yield self._thinking("Loading analysis results from database…")
        tx_data: dict[str, Any] = {}
        vis_data: dict[str, Any] = {}

        try:
            tx_rec = await self._videos.get_analysis_result(video_id, "transcription")
            if tx_rec:
                tx_data = tx_rec.result
        except Exception as exc:
            log.warning("no_transcription_data", video_id=video_id, error=str(exc))

        try:
            vis_rec = await self._videos.get_analysis_result(video_id, "vision")
            if vis_rec:
                vis_data = vis_rec.result
        except Exception as exc:
            log.warning("no_vision_data", video_id=video_id, error=str(exc))

        if not tx_data and not vis_data:
            yield self._chunk(
                "No analysis results found for this video. "
                "Please run a full analysis first (e.g. 'analyse the video') "
                "before generating a report."
            )
            yield self._complete(
                "No analysis data available — run analysis first.",
                confidence=0.5,
            )
            return

        # ── Probe video for metadata ──────────────────────────────────────────
        duration_s = tx_data.get("duration_s", 0.0)
        video_filename = Path(video_path).name

        report_data = {
            "title": f"Video Analysis Report — {video_filename}",
            "video_filename": video_filename,
            "duration_s": duration_s,
            "summary": tx_data.get("summary", ""),
            "transcript": tx_data.get("text", ""),
            "segments": tx_data.get("segments", []),
            "speaker_turns": tx_data.get("speaker_turns", []),
            "detected_objects": vis_data.get("detected_objects", []),
            "frame_captions": vis_data.get("frame_captions", []),
            "ocr_text_blocks": vis_data.get("ocr_text_blocks", []),
            "graph_detections": vis_data.get("graph_detections", []),
        }

        out_dir = self._settings.output_dir / video_id / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)

        generated: list[dict[str, str]] = []

        # ── Generate PDF ──────────────────────────────────────────────────────
        if "pdf" in formats:
            pdf_path = str(out_dir / f"{video_id}.pdf")
            args = {"report_data": report_data, "output_path": pdf_path}
            yield self._thinking("Generating PDF report…")
            yield self._tool_start("report", "generate_pdf", args)
            try:
                r = await self._tool("report", "generate_pdf", args, timeout=60.0)
                size_kb = r["size_bytes"] // 1024
                yield self._tool_done("report", "generate_pdf", f"PDF ready ({size_kb} KB)")
                generated.append({"type": "pdf", "path": r["output_path"]})
            except Exception as exc:
                yield self._tool_fail("report", "generate_pdf", str(exc))

        # ── Generate PPTX ─────────────────────────────────────────────────────
        if "pptx" in formats:
            pptx_path = str(out_dir / f"{video_id}.pptx")
            args = {"report_data": report_data, "output_path": pptx_path}
            yield self._thinking("Generating PPTX presentation…")
            yield self._tool_start("report", "generate_pptx", args)
            try:
                r = await self._tool("report", "generate_pptx", args, timeout=60.0)
                size_kb = r["size_bytes"] // 1024
                yield self._tool_done("report", "generate_pptx", f"PPTX ready ({size_kb} KB)")
                generated.append({"type": "pptx", "path": r["output_path"]})
            except Exception as exc:
                yield self._tool_fail("report", "generate_pptx", str(exc))

        # ── Format response ───────────────────────────────────────────────────
        if generated:
            lines = ["**Reports generated:**"]
            for gf in generated:
                lines.append(f"  - {gf['type'].upper()}: `{gf['path']}`")
            response = "\n".join(lines)
        else:
            response = "Report generation failed. Check logs for details."

        from src.agents.transcription_agent import _chunk_text
        for chunk in _chunk_text(response, size=80):
            yield self._chunk(chunk)

        complete = self._complete(response, confidence=0.95)
        complete.generated_files = generated
        yield complete
