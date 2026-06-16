"""FFmpeg + OpenCV helpers for audio and frame extraction.

FFmpeg binary comes bundled via imageio-ffmpeg — no system install needed.
"""
from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def _ffmpeg() -> str:
    import imageio_ffmpeg  # type: ignore[import]

    return imageio_ffmpeg.get_ffmpeg_exe()


# ── Data types ─────────────────────────────────────────────────────────────────

@dataclass
class VideoInfo:
    width: int
    height: int
    fps: float
    duration_s: float
    total_frames: int
    has_audio: bool


@dataclass
class ExtractedAudio:
    path: Path
    duration_s: float
    sample_rate: int = 16000
    channels: int = 1


@dataclass
class ExtractedFrame:
    path: Path
    frame_index: int
    timestamp_s: float


@dataclass
class ExtractionResult:
    audio: ExtractedAudio | None
    frames: list[ExtractedFrame] = field(default_factory=list)


# ── Probe ──────────────────────────────────────────────────────────────────────

def probe_video(video_path: str | Path) -> VideoInfo:
    """Read video metadata without decoding frames."""
    import json

    ffprobe_path = _ffmpeg().replace("ffmpeg", "ffprobe")
    # imageio-ffmpeg ships ffprobe alongside ffmpeg
    probe_exe = Path(ffprobe_path)
    if not probe_exe.exists():
        # Fall back to OpenCV if ffprobe is absent
        return _probe_with_opencv(video_path)

    cmd = [
        str(probe_exe),
        "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        str(video_path),
    ]
    out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    info = json.loads(out)

    video_stream = next(
        (s for s in info.get("streams", []) if s.get("codec_type") == "video"),
        None,
    )
    audio_stream = next(
        (s for s in info.get("streams", []) if s.get("codec_type") == "audio"),
        None,
    )

    if video_stream is None:
        raise ValueError(f"No video stream found in {video_path}")

    w = int(video_stream.get("width", 0))
    h = int(video_stream.get("height", 0))

    # fps is stored as "30000/1001" fraction
    fps_str = video_stream.get("r_frame_rate", "30/1")
    num, den = (int(x) for x in fps_str.split("/"))
    fps = num / den if den else 30.0

    duration = float(info.get("format", {}).get("duration", 0))
    total = int(video_stream.get("nb_frames", 0)) or int(fps * duration)

    return VideoInfo(
        width=w, height=h, fps=fps,
        duration_s=duration, total_frames=total,
        has_audio=audio_stream is not None,
    )


def _probe_with_opencv(video_path: str | Path) -> VideoInfo:
    import cv2  # type: ignore[import]

    # Force the FFmpeg backend — the default DirectShow backend on Windows
    # initialises COM apartments that corrupt the MCP subprocess's stdio pipes.
    cap = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total / fps if fps else 0.0
        return VideoInfo(
            width=w, height=h, fps=fps,
            duration_s=duration, total_frames=total,
            has_audio=False,  # OpenCV can't tell
        )
    finally:
        cap.release()


# ── Audio extraction ───────────────────────────────────────────────────────────

def extract_audio(
    video_path: str | Path,
    output_path: str | Path | None = None,
    sample_rate: int = 16000,
) -> ExtractedAudio:
    """Extract mono WAV audio from video using FFmpeg.

    If *output_path* is None a temp file is created in the system temp dir;
    caller owns the file and must delete it when done.
    """
    video_path = Path(video_path)

    if output_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        out = Path(tmp.name)
    else:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        _ffmpeg(),
        "-y",
        "-i", str(video_path),
        "-vn",                          # no video
        "-acodec", "pcm_s16le",        # linear PCM
        "-ar", str(sample_rate),        # target sample rate
        "-ac", "1",                     # mono
        str(out),
    ]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg audio extraction failed:\n{result.stderr.decode(errors='replace')}"
        )

    # Derive duration from output file via OpenCV-style probe
    probe = _probe_audio_duration(out)
    return ExtractedAudio(path=out, duration_s=probe, sample_rate=sample_rate, channels=1)


def _probe_audio_duration(wav_path: Path) -> float:
    """Quick WAV duration via header — avoids a second ffprobe call."""
    try:
        import wave

        with wave.open(str(wav_path), "rb") as wf:
            return wf.getnframes() / wf.getframerate()
    except Exception:
        return 0.0


# ── Frame extraction ───────────────────────────────────────────────────────────

def extract_frames(
    video_path: str | Path,
    output_dir: str | Path,
    *,
    max_frames: int = 30,
    target_width: int = 640,
) -> list[ExtractedFrame]:
    """Extract up to *max_frames* evenly-spaced frames using OpenCV.

    Frames are saved as JPEG at *target_width* (aspect ratio preserved).
    """
    import cv2  # type: ignore[import]

    video_path = Path(video_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

        if total <= 0:
            return []

        step = max(1, total // max_frames)
        indices = list(range(0, total, step))[:max_frames]

        results: list[ExtractedFrame] = []
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                continue

            # Resize preserving aspect ratio
            h, w = frame.shape[:2]
            if w > target_width:
                scale = target_width / w
                frame = cv2.resize(
                    frame, (target_width, int(h * scale)),
                    interpolation=cv2.INTER_AREA,
                )

            frame_path = out_dir / f"frame_{idx:06d}.jpg"
            cv2.imwrite(str(frame_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            results.append(
                ExtractedFrame(
                    path=frame_path,
                    frame_index=idx,
                    timestamp_s=idx / fps,
                )
            )

        return results
    finally:
        cap.release()


def sample_keyframes(
    video_path: str | Path,
    output_dir: str | Path,
    *,
    n_frames: int = 8,
    target_width: int = 640,
) -> list[ExtractedFrame]:
    """Sample *n_frames* frames distributed across the video for captioning.

    Prefers I-frames (OpenCV scene changes) but falls back to uniform sampling
    if the video is short or codec doesn't expose scene boundaries.
    """
    # For simplicity and reliability, use uniform sampling.
    # True keyframe detection requires decoding packets — overkill for 1-min clips.
    return extract_frames(
        video_path,
        output_dir,
        max_frames=n_frames,
        target_width=target_width,
    )
