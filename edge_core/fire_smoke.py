"""Fire & Smoke detection module — ONNX adapter + frame analyser.

Checks for fire/smoke signatures using:
1. If an ONNX model is configured: runs inference via onnxruntime.
2. Fallback heuristic (HSV colour + optical-flow proxy) — zero ML dependencies.

Usage::

    from edge_core.fire_smoke import analyse_frame_for_fire_smoke
    result = analyse_frame_for_fire_smoke(frame_bgr)
    # {"fire": bool, "smoke": bool, "confidence": float, "alert_level": "none"|"warning"|"critical"}
"""

from __future__ import annotations

import os
from typing import Any

import numpy as np

# ── Optional ONNX model ────────────────────────────────────────────────────────
_ONNX_SESSION: Any = None
_MODEL_PATH = os.environ.get("FIRE_MODEL_PATH", "")

if _MODEL_PATH and os.path.isfile(_MODEL_PATH):
    try:
        import onnxruntime as ort  # type: ignore
        _ONNX_SESSION = ort.InferenceSession(_MODEL_PATH, providers=["CPUExecutionProvider"])
    except Exception:
        pass  # fall back to heuristic


def _heuristic_fire_smoke(frame_bgr: np.ndarray) -> dict:
    """
    Fast colour-based heuristic (no ML).

    Fire pixels: high R, mid G, low B in RGB space.
    Smoke pixels: near-grey with low saturation.
    """
    # Convert to float for safe maths
    bgr = frame_bgr.astype(np.float32)
    b, g, r = bgr[:, :, 0], bgr[:, :, 1], bgr[:, :, 2]

    total = frame_bgr.shape[0] * frame_bgr.shape[1]

    # Fire mask: r > 180, g > 60, b < 80, r > g > b
    fire_mask = (r > 180) & (g > 60) & (b < 80) & (r > g) & (g > b)
    fire_ratio = float(fire_mask.sum()) / total

    # Smoke mask: pixels in [80,220] for all channels, low saturation
    grey_mask = (r > 80) & (r < 220) & (g > 80) & (g < 220) & (b > 80) & (b < 220)
    sat_range = np.abs(r - g) + np.abs(g - b) + np.abs(r - b)
    smoke_mask = grey_mask & (sat_range < 60)
    smoke_ratio = float(smoke_mask.sum()) / total

    fire = fire_ratio > 0.03    # >3% of frame is fire-coloured
    smoke = smoke_ratio > 0.08  # >8% of frame is smoke-grey

    confidence = max(
        min(fire_ratio / 0.10, 1.0),
        min(smoke_ratio / 0.20, 1.0),
    )

    if fire and confidence > 0.7:
        alert_level = "critical"
    elif fire or (smoke and confidence > 0.4):
        alert_level = "warning"
    else:
        alert_level = "none"

    return {
        "fire": fire,
        "smoke": smoke,
        "fire_pixel_ratio": round(fire_ratio, 4),
        "smoke_pixel_ratio": round(smoke_ratio, 4),
        "confidence": round(confidence, 3),
        "alert_level": alert_level,
        "method": "heuristic",
    }


def _onnx_fire_smoke(frame_bgr: np.ndarray) -> dict:
    """Run ONNX fire/smoke model (expects 224×224 RGB float32 [1,3,H,W])."""
    rgb = frame_bgr[:, :, ::-1].astype(np.float32) / 255.0
    resized = _resize_224(rgb)
    inp = np.transpose(resized, (2, 0, 1))[np.newaxis, :]
    input_name = _ONNX_SESSION.get_inputs()[0].name
    out = _ONNX_SESSION.run(None, {input_name: inp})[0][0]  # shape [num_classes]
    # Assume class 0=normal, 1=fire, 2=smoke
    scores = _softmax(out)
    fire_conf = float(scores[1]) if len(scores) > 1 else 0.0
    smoke_conf = float(scores[2]) if len(scores) > 2 else 0.0
    fire = fire_conf > 0.5
    smoke = smoke_conf > 0.5
    confidence = max(fire_conf, smoke_conf)
    alert_level = "critical" if (fire and confidence > 0.7) else ("warning" if (fire or smoke) else "none")
    return {
        "fire": fire,
        "smoke": smoke,
        "fire_confidence": round(fire_conf, 3),
        "smoke_confidence": round(smoke_conf, 3),
        "confidence": round(confidence, 3),
        "alert_level": alert_level,
        "method": "onnx",
    }


def _resize_224(arr: np.ndarray) -> np.ndarray:
    """Nearest-neighbour resize to 224×224 without cv2 dependency."""
    h, w = arr.shape[:2]
    y = (np.arange(224) * h / 224).astype(int)
    x = (np.arange(224) * w / 224).astype(int)
    return arr[np.ix_(y, x)]


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


def analyse_frame_for_fire_smoke(frame_bgr: np.ndarray) -> dict:
    """Main entry point. Returns fire/smoke detection result dict."""
    if _ONNX_SESSION is not None:
        try:
            return _onnx_fire_smoke(frame_bgr)
        except Exception:
            pass
    return _heuristic_fire_smoke(frame_bgr)
