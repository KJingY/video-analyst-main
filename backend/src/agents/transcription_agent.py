"""Transcription Agent.

Handles: TRANSCRIBE, SUMMARIZE intents.

Workflow:
  1. Check DB cache — if results exist, format and return without re-running.
  2. If no cache: extract audio → transcribe (Whisper) → summarize → speaker turns
  3. Persist to DB
  4. Stream formatted text back
"""
from __future__ import annotations

import uuid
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


class TranscriptionAgent(BaseAgent):
    kind = AgentKind.TRANSCRIPTION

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
        intent: str = "transcribe",
        model_size: str = "base",
        n_summary_sentences: int = 5,
        **_: Any,
    ) -> AsyncIterator[AgentEvent]:
        self._tools_called = []

        # ── Cache check: skip Whisper if transcript already exists ────────────
        cached = await self._videos.get_analysis_result(video_id, "transcription")
        if cached and cached.result.get("text") is not None:
            yield self._thinking("Reading transcript from database…")
            response = _format_transcript_response(cached.result, intent)
            for chunk in _chunk_text(response, size=80):
                yield self._chunk(chunk)
            yield self._complete(response, confidence=0.95)
            return

        # ── Fresh run ─────────────────────────────────────────────────────────
        work_dir = self._settings.output_dir / video_id / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        audio_path = str(work_dir / "audio.wav")

        yield self._thinking(f"Extracting audio from {Path(video_path).name}…")

        args = {"video_path": video_path, "output_path": audio_path}
        yield self._tool_start("video_processing", "extract_audio", args)
        try:
            audio_info = await self._tool("video_processing", "extract_audio", args, timeout=120.0)
            yield self._tool_done(
                "video_processing", "extract_audio",
                f"Audio extracted — {audio_info['duration_s']:.1f}s at {audio_info['sample_rate']} Hz",
            )
        except Exception as exc:
            yield self._tool_fail("video_processing", "extract_audio", str(exc))
            yield self._error(f"Audio extraction failed: {exc}")
            return

        yield self._thinking(f"Transcribing with Whisper {model_size}…")
        tx_args = {"audio_path": audio_path, "model_size": model_size}
        yield self._tool_start("transcription", "transcribe_video", tx_args)
        try:
            tx = await self._tool("transcription", "transcribe_video", tx_args, timeout=300.0)
            yield self._tool_done(
                "transcription", "transcribe_video",
                f"Transcribed {len(tx['segments'])} segments in {tx['language']}",
            )
        except Exception as exc:
            yield self._tool_fail("transcription", "transcribe_video", str(exc))
            yield self._error(f"Transcription failed: {exc}")
            return

        full_text: str = tx["text"]

        summary_text = ""
        if intent in ("summarize", "full_analysis") and full_text:
            yield self._thinking("Summarising transcript…")
            sm_args = {"text": full_text, "n_sentences": n_summary_sentences}
            yield self._tool_start("transcription", "summarize_transcript", sm_args)
            try:
                sm = await self._tool("transcription", "summarize_transcript", sm_args)
                summary_text = sm["summary"]
                yield self._tool_done(
                    "transcription", "summarize_transcript",
                    f"Summary: {sm['sentence_count']} of {sm['original_sentence_count']} sentences",
                )
            except Exception as exc:
                yield self._tool_fail("transcription", "summarize_transcript", str(exc))

        speaker_turns: list[dict] = []
        if tx["segments"]:
            sp_args = {"segments": tx["segments"]}
            yield self._tool_start("transcription", "extract_speakers", sp_args)
            try:
                sp = await self._tool("transcription", "extract_speakers", sp_args)
                speaker_turns = sp["turns"]
                yield self._tool_done(
                    "transcription", "extract_speakers",
                    f"Detected {len({t['speaker'] for t in speaker_turns})} speaker(s)",
                )
            except Exception as exc:
                yield self._tool_fail("transcription", "extract_speakers", str(exc))

        result_data = {
            "text": full_text,
            "segments": tx["segments"],
            "summary": summary_text,
            "speaker_turns": speaker_turns,
            "language": tx.get("language", ""),
            "language_probability": tx.get("language_probability", 0.0),
            "duration_s": tx.get("duration_s", 0.0),
        }
        try:
            await self._videos.upsert_analysis_result(
                id=str(uuid.uuid4()),
                video_id=video_id,
                analysis_type="transcription",
                result=result_data,
            )
        except Exception as exc:
            log.warning("db_write_failed", type="transcription", error=str(exc))

        response = _format_transcript_response(result_data, intent)
        for chunk in _chunk_text(response, size=80):
            yield self._chunk(chunk)
        yield self._complete(response, confidence=0.95)


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _format_transcript_response(data: dict, intent: str) -> str:
    """Format a transcription result dict into a markdown response string."""
    full_text: str = data.get("text", "")
    summary_text: str = data.get("summary", "")
    speaker_turns: list[dict] = data.get("speaker_turns", [])
    language: str = data.get("language", "")
    segments: list[dict] = data.get("segments", [])

    lines: list[str] = []

    if summary_text:
        lines.append("**Summary**\n" + summary_text)

    if speaker_turns:
        lines.append("\n**Speaker Turns**")
        for t in speaker_turns[:8]:
            lines.append(f"*{t['speaker']}* [{t['start']:.1f}s–{t['end']:.1f}s]: {t['text']}")
        if len(speaker_turns) > 8:
            lines.append(f"…and {len(speaker_turns) - 8} more turns")

    if full_text and intent != "summarize":
        lang_tag = f", {language}" if language else ""
        preview = full_text[:500] + ("…" if len(full_text) > 500 else "")
        lines.append(
            f"\n**Transcript** ({len(segments)} segments{lang_tag})\n{preview}"
        )

    return "\n".join(lines) or "No speech detected in the video."


def _chunk_text(text: str, size: int = 80) -> list[str]:
    """Split text into word-boundary chunks of ~size chars for streaming."""
    words = text.split(" ")
    chunks, current = [], ""
    for word in words:
        if len(current) + len(word) + 1 > size:
            if current:
                chunks.append(current + " ")
            current = word
        else:
            current = (current + " " + word).strip()
    if current:
        chunks.append(current)
    return chunks
