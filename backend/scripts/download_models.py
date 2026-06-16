"""Pre-download all ML models so the first analysis run is fast.

Run once after installing Phase 3 deps:
    python scripts/download_models.py

Models downloaded:
  - faster-whisper base (~150 MB, stored in HuggingFace cache)
  - YOLOv8n (~6 MB, stored in ultralytics cache)
  - BLIP image-captioning-base (~990 MB, stored in HuggingFace cache)
  - EasyOCR English (~50 MB, stored in ~/.EasyOCR)

All optional — the app degrades gracefully if a model can't be downloaded.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Backend root on path
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))


def _ok(name: str) -> None:
    print(f"  [OK] {name}")


def _warn(name: str, err: str) -> None:
    print(f"  [WARN] {name}: {err}")


def download_whisper(size: str = "base") -> None:
    print(f"\nDownloading faster-whisper ({size})...")
    try:
        from faster_whisper import WhisperModel  # type: ignore[import]
        _ = WhisperModel(size, device="cpu", compute_type="int8")
        _ok(f"whisper-{size}")
    except Exception as e:
        _warn("faster-whisper", str(e))


def download_yolo() -> None:
    print("\nDownloading YOLOv8n...")
    try:
        from ultralytics import YOLO  # type: ignore[import]
        _ = YOLO("yolov8n.pt")
        _ok("yolov8n")
    except ImportError:
        _warn("yolo", "ultralytics not installed — run: pip install ultralytics")
    except Exception as e:
        _warn("yolo", str(e))


def download_blip() -> None:
    print("\nDownloading BLIP image-captioning-base (~1 GB)...")
    try:
        from transformers import BlipProcessor, BlipForConditionalGeneration  # type: ignore[import]
        BlipProcessor.from_pretrained("Salesforce/blip-image-captioning-base")
        BlipForConditionalGeneration.from_pretrained("Salesforce/blip-image-captioning-base")
        _ok("blip-image-captioning-base")
    except ImportError:
        _warn("blip", "transformers not installed — run: pip install transformers torch")
    except Exception as e:
        _warn("blip", str(e))


def download_easyocr() -> None:
    print("\nDownloading EasyOCR English model (~50 MB)...")
    try:
        import easyocr  # type: ignore[import]
        _ = easyocr.Reader(["en"], gpu=False, verbose=False)
        _ok("easyocr-en")
    except ImportError:
        _warn("easyocr", "easyocr not installed — run: pip install easyocr")
    except Exception as e:
        _warn("easyocr", str(e))


def verify_imports() -> None:
    print("\nVerifying core imports...")
    checks = [
        ("fastmcp", "fastmcp"),
        ("opencv", "cv2"),
        ("imageio-ffmpeg", "imageio_ffmpeg"),
        ("faster-whisper", "faster_whisper"),
        ("reportlab", "reportlab"),
        ("python-pptx", "pptx"),
        ("Pillow", "PIL"),
        ("numpy", "numpy"),
    ]
    for name, mod in checks:
        try:
            __import__(mod)
            _ok(name)
        except ImportError:
            _warn(name, "not installed")


if __name__ == "__main__":
    print("=" * 60)
    print("Video Analyst — Model Pre-download")
    print("=" * 60)

    verify_imports()
    download_whisper("base")
    download_yolo()
    download_blip()
    download_easyocr()

    print("\n" + "=" * 60)
    print("Done. Start the backend with: python main.py")
    print("=" * 60)
