"""Vision Agent.

Handles: DETECT_OBJECTS, DESCRIBE_VISUAL, OCR, DETECT_GRAPHS intents.

Workflow:
  1. Check DB cache — if results exist and cover the requested intent, return
     without re-running expensive ML inference.
  2. If no cache: sample keyframes → per-frame YOLO / BLIP / EasyOCR / graph
     detection (only for the requested types).
  3. Persist to DB (upsert merges into any existing vision record).
  4. Stream formatted response.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import structlog

from src.agents.base import BaseAgent
from src.agents.events import AgentEvent, AgentKind

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.repositories.video_repo import VideoRepository
    from src.mcp_servers.registry import MCPRegistry

log = structlog.get_logger(__name__)


class VisionAgent(BaseAgent):
    kind = AgentKind.VISION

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
        intent: str = "describe_visual",
        n_frames: int = 8,
        **_: Any,
    ) -> AsyncIterator[AgentEvent]:
        self._tools_called = []

        do_objects  = intent in ("detect_objects", "full_analysis")
        do_captions = intent in ("describe_visual", "full_analysis")
        do_ocr      = intent in ("ocr", "full_analysis")
        do_graphs   = intent in ("detect_graphs", "full_analysis")

        # ── Cache check ───────────────────────────────────────────────────────
        # If a vision result already exists and the data types requested by this
        # intent were included in that run, skip re-running the ML pipeline.
        cached = await self._videos.get_analysis_result(video_id, "vision")
        if cached and cached.result.get("frames_analyzed", 0) > 0:
            data = cached.result
            cache_hit = (
                (not do_objects  or "detected_objects"  in data)
                and (not do_captions or "frame_captions"    in data)
                and (not do_ocr      or "ocr_text_blocks"   in data)
                and (not do_graphs   or "graph_detections"  in data)
            )
            if cache_hit:
                yield self._thinking("Reading visual analysis from database…")
                response = _format_vision_response(data, intent)
                from src.agents.transcription_agent import _chunk_text
                for chunk in _chunk_text(response, size=80):
                    yield self._chunk(chunk)
                yield self._complete(response, confidence=0.90)
                return

        # ── Fresh run ─────────────────────────────────────────────────────────
        frames_dir = str(self._settings.output_dir / video_id / "frames")

        yield self._thinking(f"Sampling {n_frames} keyframes…")
        kf_args = {"video_path": video_path, "output_dir": frames_dir, "n_frames": n_frames}
        yield self._tool_start("video_processing", "sample_keyframes", kf_args)
        try:
            kf_result = await self._tool("video_processing", "sample_keyframes", kf_args, timeout=60.0)
            frames = kf_result["frames"]
            yield self._tool_done(
                "video_processing", "sample_keyframes",
                f"Sampled {len(frames)} frames",
            )
        except Exception as exc:
            yield self._tool_fail("video_processing", "sample_keyframes", str(exc))
            yield self._error(f"Frame extraction failed: {exc}")
            return

        if not frames:
            yield self._chunk("No frames could be extracted from the video.")
            yield self._complete("No frames extracted.", confidence=0.5)
            return

        all_objects: list[dict] = []
        all_captions: list[dict] = []
        all_ocr: list[dict] = []
        all_graphs: list[dict] = []

        for i, frame in enumerate(frames):
            fpath = frame["path"]
            ts = frame["timestamp_s"]
            yield self._thinking(f"Analysing frame {i+1}/{len(frames)} at t={ts:.1f}s…", confidence=0.9)

            if do_objects:
                args = {"image_path": fpath, "confidence_threshold": 0.3}
                yield self._tool_start("vision", "detect_objects", args)
                try:
                    obj_r = await self._tool("vision", "detect_objects", args, timeout=60.0)
                    for obj in obj_r.get("objects", []):
                        obj["timestamp_s"] = ts
                        all_objects.append(obj)
                    yield self._tool_done(
                        "vision", "detect_objects",
                        f"{obj_r['object_count']} objects at t={ts:.1f}s",
                    )
                except Exception as exc:
                    yield self._tool_fail("vision", "detect_objects", str(exc))

            if do_captions:
                args = {"image_path": fpath}
                yield self._tool_start("vision", "generate_captions", args)
                try:
                    cap_r = await self._tool("vision", "generate_captions", args, timeout=120.0)
                    if cap_r.get("caption"):
                        all_captions.append({"caption": cap_r["caption"], "timestamp_s": ts})
                    yield self._tool_done(
                        "vision", "generate_captions",
                        cap_r.get("caption", "")[:60],
                    )
                except Exception as exc:
                    yield self._tool_fail("vision", "generate_captions", str(exc))

            if do_ocr:
                args = {"image_path": fpath, "min_confidence": 0.4}
                yield self._tool_start("vision", "extract_text_ocr", args)
                try:
                    ocr_r = await self._tool("vision", "extract_text_ocr", args, timeout=60.0)
                    for blk in ocr_r.get("text_blocks", []):
                        blk["timestamp_s"] = ts
                        all_ocr.append(blk)
                    yield self._tool_done(
                        "vision", "extract_text_ocr",
                        f"{len(ocr_r.get('text_blocks', []))} text blocks at t={ts:.1f}s",
                    )
                except Exception as exc:
                    yield self._tool_fail("vision", "extract_text_ocr", str(exc))

            if do_graphs:
                args = {"image_path": fpath}
                yield self._tool_start("vision", "detect_graphs", args)
                try:
                    gr_r = await self._tool("vision", "detect_graphs", args, timeout=30.0)
                    for gd in gr_r.get("graphs", []):
                        gd["timestamp_s"] = ts
                        all_graphs.append(gd)
                    if gr_r["graph_count"]:
                        yield self._tool_done(
                            "vision", "detect_graphs",
                            f"{gr_r['graph_count']} charts at t={ts:.1f}s",
                        )
                except Exception as exc:
                    yield self._tool_fail("vision", "detect_graphs", str(exc))

        # Merge with any existing vision record so partial runs don't erase
        # data from previous runs of other types.
        existing_data: dict = {}
        if cached:
            existing_data = dict(cached.result)

        vision_data = {
            **existing_data,
            "frames_analyzed": len(frames),
            "detected_objects": all_objects if do_objects else existing_data.get("detected_objects", []),
            "frame_captions": all_captions if do_captions else existing_data.get("frame_captions", []),
            "ocr_text_blocks": all_ocr if do_ocr else existing_data.get("ocr_text_blocks", []),
            "graph_detections": all_graphs if do_graphs else existing_data.get("graph_detections", []),
        }
        try:
            await self._videos.upsert_analysis_result(
                id=str(uuid.uuid4()),
                video_id=video_id,
                analysis_type="vision",
                result=vision_data,
            )
        except Exception as exc:
            log.warning("db_write_failed", type="vision", error=str(exc))

        response = _format_vision_response(vision_data, intent)
        from src.agents.transcription_agent import _chunk_text
        for chunk in _chunk_text(response, size=80):
            yield self._chunk(chunk)
        yield self._complete(response, confidence=0.90)


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _format_vision_response(data: dict, intent: str) -> str:
    """Format a stored vision result dict into a markdown response string."""
    all_captions: list[dict] = data.get("frame_captions", [])
    all_objects: list[dict] = data.get("detected_objects", [])
    all_ocr: list[dict] = data.get("ocr_text_blocks", [])
    all_graphs: list[dict] = data.get("graph_detections", [])
    n_frames: int = data.get("frames_analyzed", 0)

    do_objects  = intent in ("detect_objects", "full_analysis")
    do_captions = intent in ("describe_visual", "full_analysis")
    do_ocr      = intent in ("ocr", "full_analysis")
    do_graphs   = intent in ("detect_graphs", "full_analysis")

    lines: list[str] = []

    if do_captions and all_captions:
        lines.append(f"**Visual Description** ({n_frames} frames)")
        for cap in all_captions[:6]:
            lines.append(f"  t={cap['timestamp_s']:.1f}s: {cap['caption']}")

    if do_objects:
        if all_objects:
            counts: dict[str, int] = {}
            for obj in all_objects:
                counts[obj["label"]] = counts.get(obj["label"], 0) + 1
            top = sorted(counts.items(), key=lambda x: -x[1])[:8]
            lines.append("\n**Detected Objects**")
            for lbl, cnt in top:
                lines.append(f"  {lbl}: {cnt} occurrence{'s' if cnt != 1 else ''}")
        else:
            lines.append("\n**Detected Objects**\n  No objects detected in sampled frames.")

    if do_ocr:
        if all_ocr:
            seen: set[str] = set()
            unique_texts = []
            for blk in all_ocr:
                txt = blk.get("text", "").strip()
                if txt and txt not in seen:
                    seen.add(txt)
                    unique_texts.append(f"  t={blk['timestamp_s']:.1f}s: \"{txt}\"")
            if unique_texts:
                lines.append("\n**On-screen Text**")
                lines.extend(unique_texts[:10])
        else:
            lines.append("\n**On-screen Text**\n  No text detected in sampled frames.")

    if do_graphs:
        if all_graphs:
            lines.append("\n**Charts / Graphs Detected**")
            for gd in all_graphs[:5]:
                gtype = gd.get("chart_type", gd.get("graph_type", "unknown"))
                lines.append(
                    f"  {gtype.replace('_', ' ').title()} at t={gd['timestamp_s']:.1f}s "
                    f"(confidence {gd.get('confidence', 0):.0%})"
                )
        else:
            lines.append("\n**Charts / Graphs**\n  No charts detected in sampled frames.")

    return "\n".join(lines) or "No visual content detected."
