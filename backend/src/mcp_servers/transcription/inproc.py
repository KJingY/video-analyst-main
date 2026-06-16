"""In-process transcription — bypasses the MCP stdio subprocess.

On Windows the faster-whisper / ctranslate2 native backend deadlocks when its
thread pool initialises inside an MCP stdio subprocess (FastMCP intercepts the
subprocess's stdout/stderr, and the C++ library's stream init never completes,
so the JSON-RPC response is never sent and the client times out). The exact
same call runs in ~0.5s in-process.

This module reproduces the three transcription MCP tools as plain async
functions that run in the backend process. The registry routes the
"transcription" server here instead of spawning a subprocess.
"""
from __future__ import annotations

import asyncio
import os

# Offline + single-thread BEFORE faster_whisper/ctranslate2 import.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import structlog

log = structlog.get_logger(__name__)

# Per-process model cache, keyed by model size.
_WHISPER_CACHE: dict[str, object] = {}


def _load_whisper(model_size: str):
    from faster_whisper import WhisperModel

    if model_size not in _WHISPER_CACHE:
        log.info("whisper_loading", size=model_size)
        try:
            _WHISPER_CACHE[model_size] = WhisperModel(
                model_size, device="cpu", compute_type="int8", local_files_only=True
            )
        except Exception as exc:
            log.warning("whisper_offline_load_failed", error=str(exc), action="downloading")
            _WHISPER_CACHE[model_size] = WhisperModel(
                model_size, device="cpu", compute_type="int8"
            )
        log.info("whisper_loaded", size=model_size)
    return _WHISPER_CACHE[model_size]


def _transcribe_sync(
    audio_path: str, model_size: str, language: str | None, task: str
) -> dict:
    model = _load_whisper(model_size)
    kwargs: dict = {"task": task}
    if language:
        kwargs["language"] = language

    segments_iter, info = model.transcribe(audio_path, **kwargs)
    segments = [
        {"start": s.start, "end": s.end, "text": s.text.strip()}
        for s in segments_iter
    ]
    full_text = " ".join(s["text"] for s in segments)
    return {
        "text": full_text,
        "segments": segments,
        "language": info.language,
        "language_probability": round(info.language_probability, 3),
        "duration_s": info.duration,
    }


async def transcribe_video(
    audio_path: str,
    model_size: str = "base",
    language: str | None = None,
    task: str = "transcribe",
) -> dict:
    return await asyncio.to_thread(_transcribe_sync, audio_path, model_size, language, task)


async def summarize_transcript(text: str, n_sentences: int = 5) -> dict:
    from src.mcp_servers.transcription.summarizer import summarize

    result = await asyncio.to_thread(summarize, text, n_sentences)
    return {
        "summary": result.summary,
        "sentence_count": result.sentence_count,
        "original_sentence_count": result.original_sentence_count,
        "compression_ratio": result.compression_ratio,
    }


async def extract_speakers(segments: list[dict]) -> dict:
    from src.mcp_servers.transcription.summarizer import extract_speakers as _extract

    turns = await asyncio.to_thread(_extract, segments)
    return {"turns": turns}


# Tool-name → coroutine dispatch table used by the registry.
_TOOLS = {
    "transcribe_video": transcribe_video,
    "summarize_transcript": summarize_transcript,
    "extract_speakers": extract_speakers,
}


async def dispatch(tool: str, arguments: dict) -> dict:
    """Run a transcription tool in-process. Raises KeyError on unknown tool."""
    if tool not in _TOOLS:
        raise KeyError(f"Unknown transcription tool '{tool}'. Available: {list(_TOOLS)}")
    return await _TOOLS[tool](**(arguments or {}))
