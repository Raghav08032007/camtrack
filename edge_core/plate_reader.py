"""Plate reader slot on the shop PC.

A plate reader takes a BGR crop of a vehicle and returns {"text": str | None, "confidence": float}. CamTrack ships
no reader: the candidate open-source models have MIT code but no stated licence for their trained weights, so none
is bundled until that is settled (see docs/plan-v2/PHASE10_REPORT.md). Until then load_reader() returns None and
vehicles are counted and timed without plates.

To add one later: register a factory here, pin the model file by checksum, measure it with
scripts/plate_eval.py on labelled crops from the site's own gate camera, and only then enable it.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Optional

import numpy as np

Reader = Callable[[np.ndarray], dict[str, Any]]
_REGISTRY: dict[str, Callable[[], Reader]] = {}


def register(name: str, factory: Callable[[], Reader]) -> None:
    _REGISTRY[name] = factory


def available() -> list[str]:
    return sorted(_REGISTRY)


def load_reader(name: Optional[str] = None) -> Optional[Reader]:
    """The configured reader, or None when none is registered (the default)."""
    key = (name or os.getenv("CAMTRACK_PLATE_READER") or "").strip()
    if not key or key not in _REGISTRY:
        return None
    return _REGISTRY[key]()


def read_crop(reader: Optional[Reader], frame: Optional[np.ndarray], bbox: Any) -> Optional[dict[str, Any]]:
    """Run the reader on a vehicle's box. Returns {"plate_text", "plate_confidence"} or None. Never raises."""
    if reader is None or frame is None or not bbox or len(bbox) != 4:
        return None
    h, w = frame.shape[:2]
    box = [float(v) for v in bbox]
    if max(box) <= 1.0:  # the detector's boxes are normalised [0..1]
        box = [box[0] * w, box[1] * h, box[2] * w, box[3] * h]
    x1, y1, x2, y2 = (int(max(0, min(v, lim))) for v, lim in zip(box, (w, h, w, h)))
    if x2 - x1 < 20 or y2 - y1 < 20:
        return None
    try:
        out = reader(frame[y1:y2, x1:x2])
    except Exception:  # a broken reader must never stop the camera loop
        return None
    text = (out or {}).get("text")
    if not text:
        return None
    return {"plate_text": str(text)[:20], "plate_confidence": round(float(out.get("confidence") or 0.0), 3)}
