"""Transcription MCP server.

Exposes three tools:
  - transcribe_video    : run faster-whisper on extracted audio
  - summarize_transcript: TF-IDF extractive summarization
  - extract_speakers    : heuristic speaker turn detection

Run as a subprocess via PythonStdioTransport.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Force HuggingFace offline mode BEFORE any HF import. Behind a corporate
# SSL-inspection proxy the Hub "check for updates" request hangs ~600s before
# falling back to the local cache; offline mode skips it entirely. Models are
# pre-downloaded into ~/.cache/huggingface, so this is safe.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
# ctranslate2/OpenMP spawns a thread pool on model load. In the MCP stdio
# subprocess that init can deadlock against the parent's pipe handling; pin to
# a single OpenMP thread to avoid it (inference is still fast on short clips).
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("CT2_VERBOSE", "0")

_BACKEND = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_BACKEND))

# stdout is the JSON-RPC channel — redirect all logging to stderr.
import logging
import structlog
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))

from fastmcp import FastMCP

mcp = FastMCP("transcription")

# Per-subprocess model cache so repeated calls reuse the loaded model.
_WHISPER_CACHE: dict[str, object] = {}


def _load_whisper_sync(model_size: str):
    """Load a faster-whisper model on the calling (main) thread.

    local_files_only=True skips the HuggingFace Hub update check, which hangs
    ~600s behind a corporate SSL-inspection proxy. Falls back to a download
    only if the model isn't cached yet.
    """
    from faster_whisper import WhisperModel

    if model_size not in _WHISPER_CACHE:
        print(f"[whisper] loading {model_size} (cpu_threads=1)...", file=sys.stderr, flush=True)
        try:
            _WHISPER_CACHE[model_size] = WhisperModel(
                model_size, device="cpu", compute_type="int8",
                cpu_threads=1, local_files_only=True,
            )
        except Exception as exc:
            print(f"[whisper] offline load failed ({exc}); downloading", file=sys.stderr, flush=True)
            _WHISPER_CACHE[model_size] = WhisperModel(
                model_size, device="cpu", compute_type="int8", cpu_threads=1,
            )
        print(f"[whisper] {model_size} loaded", file=sys.stderr, flush=True)
    return _WHISPER_CACHE[model_size]


@mcp.tool()
async def transcribe_video(
    audio_path: str,
    model_size: str = "base",
    language: str | None = None,
    task: str = "transcribe",
) -> dict:
    """Transcribe audio to text using faster-whisper.

    Args:
        audio_path: Path to the WAV/MP3/M4A audio file.
        model_size: Whisper model size — tiny/base/small/medium (default base).
        language: ISO-639-1 language code, or None to auto-detect.
        task: 'transcribe' or 'translate' (to English).

    Returns:
        dict with keys: text (full transcript), segments (list of
        {start, end, text}), language, language_probability, duration_s.
    """
    # NOTE: load + inference run synchronously on the event-loop (main) thread,
    # NOT via asyncio.to_thread. ctranslate2 (faster-whisper's C++ backend)
    # initialising inside a worker thread permanently stalls this subprocess's
    # stdio pipe on Windows — the same failure mode as cv2's DirectShow backend
    # — so the JSON-RPC response never flushes and the client times out. The
    # transcription subprocess handles one request at a time, so briefly
    # blocking the loop here is harmless.
    model = _load_whisper_sync(model_size)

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


@mcp.tool()
async def summarize_transcript(
    text: str,
    n_sentences: int = 5,
) -> dict:
    """Create an extractive summary of a transcript.

    Args:
        text: Full transcript text.
        n_sentences: Number of sentences to include in the summary.

    Returns:
        dict with keys: summary, sentence_count, original_sentence_count,
        compression_ratio.
    """
    from src.mcp_servers.transcription.summarizer import summarize

    result = await asyncio.to_thread(summarize, text, n_sentences)
    return {
        "summary": result.summary,
        "sentence_count": result.sentence_count,
        "original_sentence_count": result.original_sentence_count,
        "compression_ratio": result.compression_ratio,
    }


@mcp.tool()
async def extract_speakers(
    segments: list[dict],
) -> dict:
    """Detect speaker turns from transcript segments.

    Uses a simple heuristic: pauses > 1.5 s between segments indicate a
    speaker change. Returns up to 2 labelled speakers.

    Args:
        segments: List of {start, end, text} dicts from transcribe_video.

    Returns:
        dict with key: turns (list of {speaker, start, end, text}).
    """
    from src.mcp_servers.transcription.summarizer import extract_speakers as _extract

    turns = await asyncio.to_thread(_extract, segments)
    return {"turns": turns}


if __name__ == "__main__":
    mcp.run()
