"""Background full-video analysis pipeline for StartAnalysis RPC.

Runs as an asyncio background task when the user calls StartAnalysis.
Progress is written to a shared in-memory dict so WatchAnalysisProgress
can poll it without a database round-trip per event.

Stages:
  1. probe       — get video metadata
  2. audio       — extract WAV
  3. transcribe  — Whisper transcription + summarisation
  4. frames      — sample keyframes
  5. vision      — per-frame: objects, captions, OCR, graphs
  6. done        — update DB status
"""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.repositories.video_repo import VideoRepository
    from src.mcp_servers.registry import MCPRegistry

log = structlog.get_logger(__name__)


# Vocabulary the BLIP caption uses when a data visualisation is on screen.
# Order matters: the first specific chart-type keyword found wins.
_CHART_TYPE_HINTS: tuple[tuple[str, str], ...] = (
    ("pie chart", "pie"),
    ("bar chart", "bar"),
    ("bar graph", "bar"),
    ("histogram", "bar"),
    ("line chart", "line"),
    ("line graph", "line"),
    ("scatter", "line"),
    ("table", "table"),
)
_CHART_WORDS: tuple[str, ...] = (
    "chart", "graph", "plot", "diagram", "histogram", "infographic",
)


def _caption_chart_type(caption: str) -> str | None:
    """Infer a chart type from a BLIP caption, or None if it isn't a chart.

    Returns a specific type ("pie"/"bar"/"line"/"table") when the caption names
    one, "unknown" when it only mentions a generic chart word, or None when the
    caption doesn't describe a chart at all.
    """
    if not caption:
        return None
    c = caption.lower()
    for keyword, chart_type in _CHART_TYPE_HINTS:
        if keyword in c:
            return chart_type
    if any(word in c for word in _CHART_WORDS):
        return "unknown"
    return None


async def _detect_charts(
    registry: "MCPRegistry",
    fpath: str,
    ts: float,
    caption_type: str | None,
    frame_caption: str,
) -> list[dict]:
    """Return chart/table detections for one frame.

    Primary path: the YOLO11 document-layout model. ``Table`` regions are kept
    directly; ``Picture`` regions become a chart only when the caption confirms
    one. Falls back to the OpenCV heuristic (caption-gated) if the ML model is
    unavailable.
    """
    out: list[dict] = []
    try:
        layout = await registry.call(
            "vision", "detect_layout", {"image_path": fpath}, timeout=60.0
        )
    except Exception as exc:
        log.debug("layout_detect_failed", error=str(exc))
        layout = {"available": False, "regions": []}

    if layout.get("available"):
        regions = layout.get("regions", [])
        tables = [r for r in regions if r["label"] == "Table" and r["confidence"] >= 0.45]
        pictures = [r for r in regions if r["label"] == "Picture"]

        for t in tables:
            out.append({
                "chart_type": "table",
                "confidence": round(t["confidence"], 2),
                "bounding_box": t["bbox"],
                "description": "Table",
                "corroborated": True,
                "source": "ml",
                "timestamp_s": ts,
            })

        # A Picture region is a chart only if the caption says so.
        if caption_type:
            if pictures:
                p = max(pictures, key=lambda x: x["confidence"])
                out.append({
                    "chart_type": caption_type,
                    "confidence": round(min(0.95, p["confidence"] + 0.10), 2),
                    "bounding_box": p["bbox"],
                    "description": f"{caption_type.title()} chart",
                    "corroborated": True,
                    "source": "ml+caption",
                    "timestamp_s": ts,
                })
            else:
                out.append({
                    "chart_type": caption_type,
                    "confidence": 0.70,
                    "bounding_box": [],
                    "description": f"{caption_type.title()} chart (from scene: \"{frame_caption}\")",
                    "corroborated": True,
                    "source": "caption",
                    "timestamp_s": ts,
                })
        return out

    # ── Fallback: OpenCV heuristic, gated by the caption ──────────────────────
    try:
        gr_r = await registry.call(
            "vision", "detect_graphs", {"image_path": fpath}, timeout=30.0
        )
    except Exception as exc:
        log.debug("graph_detection_failed", error=str(exc))
        return out

    for gd in gr_r.get("graphs", []):
        corroborated = caption_type is not None
        if corroborated:
            gd["confidence"] = round(min(0.97, gd["confidence"] + 0.30), 2)
        gd["corroborated"] = corroborated
        gd["source"] = "heuristic"
        if (corroborated and gd["confidence"] >= 0.50) or gd["confidence"] >= 0.75:
            gd["timestamp_s"] = ts
            out.append(gd)
    if caption_type and not gr_r.get("graphs"):
        out.append({
            "chart_type": caption_type,
            "confidence": 0.70,
            "bounding_box": [],
            "description": f"{caption_type.title()} chart (from scene: \"{frame_caption}\")",
            "corroborated": True,
            "source": "caption",
            "timestamp_s": ts,
        })
    return out


@dataclass
class PipelineProgress:
    analysis_id: str
    video_id: str
    stage: str = "queued"
    progress: float = 0.0        # 0.0 – 1.0
    message: str = ""
    status: str = "pending"      # pending | in_progress | completed | failed
    error: str = ""


# Shared in-memory progress store.
# Key: analysis_id → PipelineProgress
_PROGRESS: dict[str, PipelineProgress] = {}


def get_progress(analysis_id: str) -> PipelineProgress | None:
    return _PROGRESS.get(analysis_id)


async def run_pipeline(
    analysis_id: str,
    video_id: str,
    video_path: str,
    registry: "MCPRegistry",
    settings: "Settings",
    videos: "VideoRepository",
) -> None:
    """Entry point for asyncio.create_task(run_pipeline(...))."""
    progress = PipelineProgress(
        analysis_id=analysis_id,
        video_id=video_id,
        stage="starting",
        status="in_progress",
    )
    _PROGRESS[analysis_id] = progress

    try:
        await _execute(progress, video_id, video_path, registry, settings, videos)
    except Exception as exc:
        log.error("pipeline_failed", analysis_id=analysis_id, error=str(exc))
        progress.stage = "failed"
        progress.status = "failed"
        progress.error = str(exc)
        progress.progress = 0.0
        try:
            await videos.update_status(video_id, status="failed")
        except Exception:
            pass


async def _execute(
    progress: PipelineProgress,
    video_id: str,
    video_path: str,
    registry: "MCPRegistry",
    settings: "Settings",
    videos: "VideoRepository",
) -> None:
    work_dir = settings.output_dir / video_id / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = str(settings.output_dir / video_id / "frames")

    await videos.update_status(video_id, status="in_progress")

    # ── Stage 1: probe (5 %) ──────────────────────────────────────────────────
    _update(progress, "probe", 0.05, "Probing video metadata…")
    try:
        info = await registry.call("video_processing", "probe_video", {"video_path": video_path})
        await videos.update_metadata(
            video_id,
            duration_seconds=info["duration_s"],
            width=info["width"],
            height=info["height"],
            fps=info["fps"],
        )
        log.info("pipeline_probe", video_id=video_id, **{k: info[k] for k in ("width", "height", "fps", "duration_s")})
    except Exception as exc:
        log.warning("probe_failed", error=str(exc))

    # ── Stage 2: extract audio (15 %) ─────────────────────────────────────────
    _update(progress, "audio", 0.15, "Extracting audio…")
    audio_path = str(work_dir / "audio.wav")
    try:
        await registry.call(
            "video_processing", "extract_audio",
            {"video_path": video_path, "output_path": audio_path},
            timeout=120.0,
        )
    except Exception as exc:
        log.warning("audio_extraction_failed", error=str(exc))
        audio_path = ""

    # ── Stage 3: transcribe (40 %) ────────────────────────────────────────────
    tx_data: dict = {}
    if audio_path and Path(audio_path).exists():
        _update(progress, "transcribe", 0.30, "Transcribing audio…")
        try:
            tx = await registry.call(
                "transcription", "transcribe_video",
                {"audio_path": audio_path, "model_size": "tiny"},
                timeout=300.0,
            )
            full_text = tx.get("text", "")

            # Summarise
            summary = ""
            if full_text:
                sm = await registry.call(
                    "transcription", "summarize_transcript",
                    {"text": full_text, "n_sentences": 5},
                )
                summary = sm.get("summary", "")

            # Speaker turns
            speaker_turns: list[dict] = []
            if tx.get("segments"):
                sp = await registry.call(
                    "transcription", "extract_speakers",
                    {"segments": tx["segments"]},
                )
                speaker_turns = sp.get("turns", [])

            tx_data = {
                "text": full_text,
                "segments": tx.get("segments", []),
                "summary": summary,
                "speaker_turns": speaker_turns,
                "language": tx.get("language", ""),
                "language_probability": tx.get("language_probability", 0.0),
                "duration_s": tx.get("duration_s", 0.0),
            }
            await videos.upsert_analysis_result(
                id=str(uuid.uuid4()),
                video_id=video_id,
                analysis_type="transcription",
                result=tx_data,
            )
            _update(progress, "transcribe", 0.40, f"Transcribed {len(tx_data['segments'])} segments")
        except Exception as exc:
            log.warning("transcription_failed", error=str(exc))

    # ── Stage 4: keyframes (50 %) ─────────────────────────────────────────────
    _update(progress, "frames", 0.50, "Sampling keyframes…")
    frames: list[dict] = []
    try:
        kf = await registry.call(
            "video_processing", "sample_keyframes",
            {"video_path": video_path, "output_dir": frames_dir, "n_frames": 8},
            timeout=60.0,
        )
        frames = kf.get("frames", [])
    except Exception as exc:
        log.warning("keyframe_extraction_failed", error=str(exc))

    # ── Stage 5: vision per-frame (50 % – 90 %) ───────────────────────────────
    all_objects: list[dict] = []
    all_captions: list[dict] = []
    all_ocr: list[dict] = []
    all_graphs: list[dict] = []

    n = len(frames)
    for i, frame in enumerate(frames):
        fpath = frame["path"]
        ts = frame["timestamp_s"]
        frac = 0.50 + (i / max(n, 1)) * 0.40
        _update(progress, "vision", frac, f"Analysing frame {i+1}/{n}…")

        # Object detection
        try:
            obj_r = await registry.call(
                "vision", "detect_objects",
                {"image_path": fpath, "confidence_threshold": 0.3},
                timeout=60.0,
            )
            for obj in obj_r.get("objects", []):
                obj["timestamp_s"] = ts
                all_objects.append(obj)
        except Exception as exc:
            log.debug("object_detection_failed", frame=i, error=str(exc))

        # Captions
        frame_caption = ""
        try:
            cap_r = await registry.call(
                "vision", "generate_captions",
                {"image_path": fpath},
                timeout=120.0,
            )
            frame_caption = cap_r.get("caption", "")
            if frame_caption:
                all_captions.append({"caption": frame_caption, "timestamp_s": ts})
        except Exception as exc:
            log.debug("captioning_failed", frame=i, error=str(exc))

        # OCR
        try:
            ocr_r = await registry.call(
                "vision", "extract_text_ocr",
                {"image_path": fpath, "min_confidence": 0.4},
                timeout=60.0,
            )
            for blk in ocr_r.get("text_blocks", []):
                blk["timestamp_s"] = ts
                all_ocr.append(blk)
        except Exception as exc:
            log.debug("ocr_failed", frame=i, error=str(exc))

        # Chart / table detection — primary signal is the YOLO11 document-layout
        # model (accurate Picture/Table regions), disambiguated by the BLIP
        # caption. A "Table" region is trusted directly; a "Picture" region is a
        # chart only when the caption names one (otherwise it's just a photo).
        # The OpenCV heuristic is used only when the ML model isn't available.
        caption_type = _caption_chart_type(frame_caption)
        graphs_for_frame = await _detect_charts(
            registry, fpath, ts, caption_type, frame_caption
        )
        all_graphs.extend(graphs_for_frame)

    vis_data = {
        "frames_analyzed": n,
        # Keyframe images saved to disk, so the UI can show the frame behind
        # each detection. Only the basename is stored; the file is served by
        # GET /api/videos/{vid}/frames/{name}.
        "frames": [
            {"name": Path(f["path"]).name, "timestamp_s": f["timestamp_s"]}
            for f in frames
        ],
        "detected_objects": all_objects,
        "frame_captions": all_captions,
        "ocr_text_blocks": all_ocr,
        "graph_detections": all_graphs,
    }
    try:
        await videos.upsert_analysis_result(
            id=str(uuid.uuid4()),
            video_id=video_id,
            analysis_type="vision",
            result=vis_data,
        )
    except Exception as exc:
        log.warning("vision_db_write_failed", error=str(exc))

    # ── Stage 6: done ─────────────────────────────────────────────────────────
    _update(progress, "done", 1.0, "Analysis complete", status="completed")
    await videos.update_status(video_id, status="completed")
    log.info("pipeline_complete", analysis_id=progress.analysis_id, video_id=video_id)


def _update(
    progress: PipelineProgress,
    stage: str,
    pct: float,
    message: str,
    status: str = "in_progress",
) -> None:
    progress.stage = stage
    progress.progress = round(pct, 3)
    progress.message = message
    progress.status = status
