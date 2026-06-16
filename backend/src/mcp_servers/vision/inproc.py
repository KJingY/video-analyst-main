"""In-process vision — bypasses the MCP stdio subprocess.

Each MCP tool call was spawning a fresh subprocess and reloading YOLO/BLIP/EasyOCR
from scratch (~2 min per BLIP load × 8 frames = ~16 min total). Running in-process
with ModelManager's cache means each model loads once per backend lifetime (~30s
first run, ~0s thereafter).
"""
from __future__ import annotations

import asyncio
import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import structlog

log = structlog.get_logger(__name__)


async def detect_objects(
    image_path: str,
    confidence_threshold: float = 0.3,
    max_objects: int = 20,
) -> dict:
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


async def generate_captions(image_path: str, max_tokens: int = 64) -> dict:
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    blip = await mgr.get_blip()
    if blip is None:
        return {"caption": "", "confidence_note": "transformers not installed"}

    processor, model = blip

    def _run() -> str:
        from PIL import Image
        import torch

        img = Image.open(image_path).convert("RGB")
        inputs = processor(img, return_tensors="pt")
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_tokens)
        return processor.decode(out[0], skip_special_tokens=True)

    caption = await asyncio.to_thread(_run)
    return {"caption": caption, "confidence_note": "BLIP base model"}


async def extract_text_ocr(image_path: str, min_confidence: float = 0.4) -> dict:
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    reader = await mgr.get_ocr_reader()
    if reader is None:
        return {"text_blocks": [], "full_text": "", "warning": "easyocr not installed"}

    def _run() -> list[dict]:
        # Pass a pre-converted 2D grayscale array rather than the file path.
        # EasyOCR's internal reformat_input produces a 3-channel array for the
        # "grey" image once ultralytics/torch are loaded in the same process,
        # which makes get_image_list crash on `maximum_y, maximum_x = img.shape`
        # ("too many values to unpack"). Converting ourselves sidesteps it.
        import cv2

        bgr = cv2.imread(image_path)
        grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr is not None else image_path
        raw = reader.readtext(grey, detail=1)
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
    return {"text_blocks": blocks, "full_text": " ".join(b["text"] for b in blocks)}


async def detect_layout(image_path: str, confidence_threshold: float = 0.35) -> dict:
    """Detect document-layout regions (Picture, Table) with the YOLO11 model.

    Returns only the region types relevant to chart/table detection. When the
    weights aren't present, ``available`` is False so callers can fall back to
    the OpenCV heuristic.
    """
    from src.models.model_manager import get_model_manager

    mgr = get_model_manager()
    model = await mgr.get_layout_detector()
    if model is None:
        return {"regions": [], "available": False}

    def _run() -> list[dict]:
        results = model(image_path, conf=confidence_threshold, verbose=False)
        out = []
        for r in results:
            for box in r.boxes:
                label = r.names[int(box.cls[0])]
                if label not in ("Picture", "Table"):
                    continue
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0])
                out.append({
                    "label": label,
                    "confidence": round(float(box.conf[0]), 3),
                    "bbox": [x1, y1, x2 - x1, y2 - y1],  # x, y, w, h
                })
        return out

    regions = await asyncio.to_thread(_run)
    return {"regions": regions, "available": True}


async def detect_graphs(image_path: str) -> dict:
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


_TOOLS = {
    "detect_objects": detect_objects,
    "generate_captions": generate_captions,
    "extract_text_ocr": extract_text_ocr,
    "detect_graphs": detect_graphs,
    "detect_layout": detect_layout,
}


async def dispatch(tool: str, arguments: dict) -> dict:
    if tool not in _TOOLS:
        raise KeyError(f"Unknown vision tool '{tool}'. Available: {list(_TOOLS)}")
    return await _TOOLS[tool](**(arguments or {}))
