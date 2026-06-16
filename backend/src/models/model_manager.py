"""Lazy-loading singleton for all ML model instances.

Models are loaded on first use, not at startup, to keep boot time fast.
All blocking inference runs in a thread executor — the asyncio loop stays
responsive even while a large model is loading.

Each MCP server subprocess gets its own ModelManager instance (processes
don't share memory). That is intentional: servers are independent and the
OS can page out models that aren't actively used.
"""
from __future__ import annotations

import asyncio
from typing import Any

import structlog

log = structlog.get_logger(__name__)

_SENTINEL = object()  # marks "we tried to load and it failed"


class ModelManager:
    """Thread-safe lazy-loading container for ML models."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._whisper: Any = None
        self._yolo: Any = None
        self._layout: Any = None
        self._blip_processor: Any = None
        self._blip_model: Any = None
        self._ocr_reader: Any = None

    # ── Whisper ────────────────────────────────────────────────────────────────

    async def get_whisper(self, model_size: str = "base") -> Any:
        """Return a faster-whisper WhisperModel (CPU int8)."""
        async with self._lock:
            if self._whisper is None:
                log.info("model_loading", name="whisper", size=model_size)
                self._whisper = await asyncio.to_thread(self._load_whisper, model_size)
                log.info("model_loaded", name="whisper")
        return self._whisper

    @staticmethod
    def _load_whisper(model_size: str) -> Any:
        from faster_whisper import WhisperModel

        # local_files_only=True skips the HuggingFace Hub "check for updates"
        # network request. Behind a corporate SSL-inspection proxy that request
        # hangs for ~600s before falling back to cache; forcing offline turns a
        # 10-minute load into ~0.5s. Fall back to a networked download only if
        # the model isn't cached yet.
        try:
            return WhisperModel(
                model_size, device="cpu", compute_type="int8", local_files_only=True
            )
        except Exception as exc:
            log.warning("whisper_offline_load_failed", error=str(exc), action="downloading")
            return WhisperModel(model_size, device="cpu", compute_type="int8")

    # ── YOLO ───────────────────────────────────────────────────────────────────

    async def get_yolo(self) -> Any | None:
        """Return an ultralytics YOLO model, or None if ultralytics absent."""
        async with self._lock:
            if self._yolo is None:
                try:
                    log.info("model_loading", name="yolov8n")
                    result = await asyncio.to_thread(self._load_yolo)
                    self._yolo = result
                    log.info("model_loaded", name="yolov8n")
                except ImportError:
                    log.warning("model_unavailable", name="yolo", reason="ultralytics not installed")
                    self._yolo = _SENTINEL
                except Exception as exc:
                    log.error("model_load_failed", name="yolo", error=str(exc))
                    self._yolo = _SENTINEL
        return None if self._yolo is _SENTINEL else self._yolo

    @staticmethod
    def _load_yolo() -> Any:
        from pathlib import Path

        from ultralytics import YOLO  # type: ignore[import]

        # Prefer the local copy in backend/models/; fall back to auto-download.
        weights = Path(__file__).resolve().parents[2] / "models" / "yolov8n.pt"
        return YOLO(str(weights) if weights.exists() else "yolov8n.pt")

    # ── Document-layout YOLO (chart / table region detection) ──────────────────

    async def get_layout_detector(self) -> Any | None:
        """Return a YOLO11 document-layout model, or None if weights are absent.

        Detects DocLayNet regions (Picture, Table, …). Used together with the
        BLIP caption to locate charts/tables far more reliably than the OpenCV
        heuristic. Weights live at backend/models/yolo11n_doc_layout.pt.
        """
        async with self._lock:
            if self._layout is None:
                try:
                    log.info("model_loading", name="yolo11-doclayout")
                    self._layout = await asyncio.to_thread(self._load_layout)
                    log.info("model_loaded", name="yolo11-doclayout")
                except FileNotFoundError as exc:
                    log.warning("model_unavailable", name="layout", reason=str(exc))
                    self._layout = _SENTINEL
                except Exception as exc:
                    log.error("model_load_failed", name="layout", error=str(exc))
                    self._layout = _SENTINEL
        return None if self._layout is _SENTINEL else self._layout

    @staticmethod
    def _load_layout() -> Any:
        from pathlib import Path

        from ultralytics import YOLO  # type: ignore[import]

        # backend/src/models/model_manager.py → backend/models/...
        weights = Path(__file__).resolve().parents[2] / "models" / "yolo11n_doc_layout.pt"
        if not weights.exists():
            raise FileNotFoundError(f"layout weights not found: {weights}")
        return YOLO(str(weights))

    # ── BLIP ───────────────────────────────────────────────────────────────────

    async def get_blip(self) -> tuple[Any, Any] | None:
        """Return (BlipProcessor, BlipForConditionalGeneration), or None."""
        async with self._lock:
            if self._blip_processor is None:
                try:
                    log.info("model_loading", name="blip")
                    proc, mdl = await asyncio.to_thread(self._load_blip)
                    self._blip_processor = proc
                    self._blip_model = mdl
                    log.info("model_loaded", name="blip")
                except ImportError:
                    log.warning("model_unavailable", name="blip", reason="transformers not installed")
                    self._blip_processor = _SENTINEL
                    self._blip_model = _SENTINEL
                except Exception as exc:
                    log.error("model_load_failed", name="blip", error=str(exc))
                    self._blip_processor = _SENTINEL
                    self._blip_model = _SENTINEL
        if self._blip_processor is _SENTINEL:
            return None
        return self._blip_processor, self._blip_model

    @staticmethod
    def _load_blip() -> tuple[Any, Any]:
        from transformers import BlipForConditionalGeneration, BlipProcessor  # type: ignore[import]

        proc = BlipProcessor.from_pretrained("Salesforce/blip-image-captioning-base")
        mdl = BlipForConditionalGeneration.from_pretrained(
            "Salesforce/blip-image-captioning-base"
        )
        mdl.eval()
        return proc, mdl

    # ── EasyOCR ────────────────────────────────────────────────────────────────

    async def get_ocr_reader(self) -> Any | None:
        """Return an easyocr.Reader for English, or None if easyocr absent."""
        async with self._lock:
            if self._ocr_reader is None:
                try:
                    log.info("model_loading", name="easyocr")
                    self._ocr_reader = await asyncio.to_thread(self._load_ocr)
                    log.info("model_loaded", name="easyocr")
                except ImportError:
                    log.warning("model_unavailable", name="easyocr", reason="easyocr not installed")
                    self._ocr_reader = _SENTINEL
                except Exception as exc:
                    log.error("model_load_failed", name="easyocr", error=str(exc))
                    self._ocr_reader = _SENTINEL
        return None if self._ocr_reader is _SENTINEL else self._ocr_reader

    @staticmethod
    def _load_ocr() -> Any:
        import easyocr  # type: ignore[import]

        return easyocr.Reader(["en"], gpu=False, verbose=False)

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def unload_all(self) -> None:
        """Drop all model references so GC can reclaim memory."""
        self._whisper = None
        self._yolo = None
        self._layout = None
        self._blip_processor = None
        self._blip_model = None
        self._ocr_reader = None


_manager: ModelManager | None = None


def get_model_manager() -> ModelManager:
    global _manager
    if _manager is None:
        _manager = ModelManager()
    return _manager
