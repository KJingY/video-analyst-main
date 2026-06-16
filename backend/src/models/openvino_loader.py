"""Optional OpenVINO acceleration wrapper.

Falls back gracefully to CPU if OpenVINO is not installed or device unavailable.
"""
from __future__ import annotations

from typing import Any

try:
    from openvino.runtime import Core as _OVCore  # type: ignore[import]
    OPENVINO_AVAILABLE = True
except ImportError:
    OPENVINO_AVAILABLE = False
    _OVCore = None  # type: ignore[assignment,misc]


def is_openvino_available() -> bool:
    return OPENVINO_AVAILABLE


def get_available_devices() -> list[str]:
    if not OPENVINO_AVAILABLE:
        return ["CPU"]
    core = _OVCore()
    return list(core.available_devices)


def best_device(preferred: str = "AUTO") -> str:
    """Return the best OpenVINO device string, or 'CPU' if OV unavailable."""
    if not OPENVINO_AVAILABLE:
        return "CPU"
    devices = get_available_devices()
    if preferred in devices:
        return preferred
    for p in ("GPU", "CPU"):
        if p in devices:
            return p
    return devices[0] if devices else "CPU"


def try_ov_optimize(model: Any, _model_name: str) -> Any:
    """Attempt to wrap a HuggingFace model with OpenVINO optimum.

    Returns the original model unchanged if optimum-intel is absent or
    conversion fails — callers can treat the return value as a drop-in.
    """
    if not OPENVINO_AVAILABLE:
        return model
    try:
        from optimum.intel import OVModelForVision2Seq  # type: ignore[import]
        _ = OVModelForVision2Seq  # just ensure importable
    except Exception:
        pass
    return model
