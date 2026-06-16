"""Vision MCP server.

Exposes four tools:
  - detect_objects   : YOLOv8n object detection on a frame
  - generate_captions: BLIP image captioning on a frame
  - extract_text_ocr : EasyOCR text extraction from a frame
  - detect_graphs    : OpenCV heuristic chart/graph detection

Run as a subprocess via PythonStdioTransport.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Force HuggingFace offline mode BEFORE any HF import (BLIP/transformers).
# Behind a corporate SSL-inspection proxy the Hub update-check request hangs
# ~600s before falling back to cache; offline mode skips it. Models are
# pre-downloaded into ~/.cache/huggingface, so this is safe.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

_BACKEND = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_BACKEND))

# stdout is the JSON-RPC channel — redirect all logging to stderr.
import logging
import structlog
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))

# Pre-import cv2 in the main thread before any tools run.
# The default DirectShow/MSMF backend on Windows initialises COM apartments
# that corrupt MCP stdio pipes when first imported inside a thread-pool worker.
try:
    import cv2  # type: ignore[import]  # noqa: F401
except ImportError:
    cv2 = None  # type: ignore[assignment]

from fastmcp import FastMCP

mcp = FastMCP("vision")


@mcp.tool()
async def detect_objects(
    image_path: str,
    confidence_threshold: float = 0.3,
    max_objects: int = 20,
) -> dict:
    """Detect objects in a video frame using YOLOv8n.

    Args:
        image_path: Path to a JPEG/PNG frame image.
        confidence_threshold: Minimum detection confidence (0–1).
        max_objects: Cap on number of returned detections.

    Returns:
        dict with keys: objects (list of {label, confidence, bbox}),
        object_count. Empty list if ultralytics is not installed.
    """
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    yolo = await mgr.get_yolo()
    if yolo is None:
        return {"objects": [], "object_count": 0, "warning": "ultralytics not installed"}

    def _run() -> list[dict]:
        results = yolo(image_path, conf=confidence_threshold, verbose=False)
        detections = []
        for r in results:
            for box in r.boxes:
                label = r.names[int(box.cls[0])]
                conf = float(box.conf[0])
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0])
                detections.append({
                    "label": label,
                    "confidence": round(conf, 3),
                    "bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
                })
        detections.sort(key=lambda d: -d["confidence"])
        return detections[:max_objects]

    objects = await asyncio.to_thread(_run)
    return {"objects": objects, "object_count": len(objects)}


@mcp.tool()
async def generate_captions(
    image_path: str,
    max_tokens: int = 64,
) -> dict:
    """Generate a natural-language caption for a video frame using BLIP.

    Args:
        image_path: Path to a JPEG/PNG frame image.
        max_tokens: Maximum caption length in tokens.

    Returns:
        dict with keys: caption, confidence_note. Empty caption if
        transformers is not installed.
    """
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    blip = await mgr.get_blip()
    if blip is None:
        return {"caption": "", "confidence_note": "transformers not installed"}

    processor, model = blip

    def _run() -> str:
        from PIL import Image  # type: ignore[import]
        import torch  # type: ignore[import]

        img = Image.open(image_path).convert("RGB")
        inputs = processor(img, return_tensors="pt")
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_tokens)
        return processor.decode(out[0], skip_special_tokens=True)

    caption = await asyncio.to_thread(_run)
    return {"caption": caption, "confidence_note": "BLIP base model"}


@mcp.tool()
async def extract_text_ocr(
    image_path: str,
    min_confidence: float = 0.4,
) -> dict:
    """Extract text from a video frame using EasyOCR.

    Args:
        image_path: Path to a JPEG/PNG frame image.
        min_confidence: Filter out detections below this confidence.

    Returns:
        dict with keys: text_blocks (list of {text, confidence, bbox}),
        full_text. Empty if easyocr is not installed.
    """
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    reader = await mgr.get_ocr_reader()
    if reader is None:
        return {"text_blocks": [], "full_text": "", "warning": "easyocr not installed"}

    def _run() -> list[dict]:
        raw = reader.readtext(image_path, detail=1)
        blocks = []
        for bbox_pts, text, conf in raw:
            if conf < min_confidence:
                continue
            xs = [p[0] for p in bbox_pts]
            ys = [p[1] for p in bbox_pts]
            blocks.append({
                "text": text,
                "confidence": round(conf, 3),
                "bbox": {
                    "x1": int(min(xs)), "y1": int(min(ys)),
                    "x2": int(max(xs)), "y2": int(max(ys)),
                },
            })
        return blocks

    blocks = await asyncio.to_thread(_run)
    full_text = " ".join(b["text"] for b in blocks)
    return {"text_blocks": blocks, "full_text": full_text}


@mcp.tool()
async def detect_graphs(
    image_path: str,
) -> dict:
    """Detect charts, graphs, and tables in a video frame using OpenCV.

    No ML model required — uses heuristic contour and line analysis.

    Args:
        image_path: Path to a JPEG/PNG frame image.

    Returns:
        dict with keys: graphs (list of {chart_type, confidence,
        bounding_box, description}), graph_count.
    """
    from src.mcp_servers.vision.graph_detector import detect_graphs as _detect

    detections = await asyncio.to_thread(_detect, image_path)
    return {
        "graphs": [
            {
                "chart_type": d.chart_type,
                "confidence": d.confidence,
                "bounding_box": list(d.bounding_box),
                "description": d.description,
            }
            for d in detections
        ],
        "graph_count": len(detections),
    }


if __name__ == "__main__":
    mcp.run()
