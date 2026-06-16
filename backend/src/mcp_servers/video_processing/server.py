"""Video Processing MCP server.

Exposes four tools:
  - probe_video     : metadata (dimensions, fps, duration)
  - extract_audio   : pull WAV from an MP4
  - extract_frames  : dump N evenly-spaced JPEG frames
  - sample_keyframes: pick N representative frames for captioning

Run as a subprocess via PythonStdioTransport; the MCPRegistry starts it.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Ensure the backend root (video-analyst/backend/) is on sys.path
# so `src.*` imports resolve when this script runs as a subprocess.
_BACKEND = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_BACKEND))

# stdout is the JSON-RPC channel — redirect all logging to stderr.
import logging
import structlog
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))

# Pre-import cv2 here in the main thread so the first-time Windows DLL
# initialisation (OpenCL / DirectShow COM setup) happens before any
# background threads are spawned.  Without this, the first cv2 import
# inside a thread-pool worker can block indefinitely on Windows,
# preventing the MCP tool from ever returning a response.
try:
    import cv2  # type: ignore[import]  # noqa: F401
except ImportError:
    cv2 = None  # type: ignore[assignment]

from fastmcp import FastMCP

mcp = FastMCP("video-processing")


@mcp.tool()
async def extract_audio(
    video_path: str,
    output_path: str,
    sample_rate: int = 16000,
) -> dict:
    """Extract mono WAV audio from a video file.

    Args:
        video_path: Absolute path to the source MP4.
        output_path: Where to write the WAV file.
        sample_rate: Target sample rate in Hz (default 16000 for Whisper).

    Returns:
        dict with keys: audio_path, duration_s, sample_rate, channels.
    """
    from src.mcp_servers.video_processing.extractor import extract_audio as _extract

    result = await asyncio.to_thread(_extract, video_path, output_path, sample_rate)
    return {
        "audio_path": str(result.path),
        "duration_s": result.duration_s,
        "sample_rate": result.sample_rate,
        "channels": result.channels,
    }


@mcp.tool()
async def extract_frames(
    video_path: str,
    output_dir: str,
    max_frames: int = 30,
    target_width: int = 640,
) -> dict:
    """Extract evenly-spaced JPEG frames from a video.

    Args:
        video_path: Absolute path to the source MP4.
        output_dir: Directory where frame JPEGs will be written.
        max_frames: Maximum number of frames to extract.
        target_width: Resize frames to this width (aspect ratio preserved).

    Returns:
        dict with keys: frames (list of {path, frame_index, timestamp_s}),
        frame_count.
    """
    from src.mcp_servers.video_processing.extractor import extract_frames as _extract

    frames = await asyncio.to_thread(
        _extract, video_path, output_dir,
        max_frames=max_frames, target_width=target_width,
    )
    return {
        "frames": [
            {"path": str(f.path), "frame_index": f.frame_index, "timestamp_s": f.timestamp_s}
            for f in frames
        ],
        "frame_count": len(frames),
    }


@mcp.tool()
async def sample_keyframes(
    video_path: str,
    output_dir: str,
    n_frames: int = 8,
    target_width: int = 640,
) -> dict:
    """Sample representative keyframes for captioning/analysis.

    Distributes frame picks evenly across the video duration. Suitable for
    feeding to BLIP captioning or YOLO detection tools.

    Args:
        video_path: Absolute path to the source MP4.
        output_dir: Directory where frame JPEGs will be written.
        n_frames: How many keyframes to sample (default 8).
        target_width: Resize frames to this width.

    Returns:
        dict with keys: frames (list of {path, frame_index, timestamp_s}),
        frame_count.
    """
    from src.mcp_servers.video_processing.extractor import sample_keyframes as _sample

    frames = await asyncio.to_thread(
        _sample, video_path, output_dir,
        n_frames=n_frames, target_width=target_width,
    )
    return {
        "frames": [
            {"path": str(f.path), "frame_index": f.frame_index, "timestamp_s": f.timestamp_s}
            for f in frames
        ],
        "frame_count": len(frames),
    }


@mcp.tool()
async def probe_video(video_path: str) -> dict:
    """Return metadata about a video file (dimensions, fps, duration, audio).

    Args:
        video_path: Absolute path to the MP4.

    Returns:
        dict with keys: width, height, fps, duration_s, total_frames, has_audio.
    """
    from src.mcp_servers.video_processing.extractor import probe_video as _probe

    info = await asyncio.to_thread(_probe, video_path)
    return {
        "width": info.width,
        "height": info.height,
        "fps": info.fps,
        "duration_s": info.duration_s,
        "total_frames": info.total_frames,
        "has_audio": info.has_audio,
    }


if __name__ == "__main__":
    mcp.run()
