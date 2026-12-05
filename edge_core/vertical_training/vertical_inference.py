"""Vertical Inference Engine (Step 3 — Real ONNX Only, Zero Stubs).

Loads a checksum-verified vertical ONNX model if usable, or cleanly reports
that no vertical model is available instead of fabricating stub detections.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np

from edge_core.vertical_training.annotation_schema import get_alert_classes, get_critical_classes
from edge_core.vertical_training.model_registry import get_registry


class VerticalInferenceEngine:
    def __init__(self, vertical: str) -> None:
        self.vertical = vertical.lower()
        self.registry = get_registry()
        self.model_path, self.meta = self.registry.get_model(self.vertical)
        self.class_names = self.meta.get("class_names", [])
        self.alert_classes = set(get_alert_classes(self.vertical))
        self.critical_classes = set(get_critical_classes(self.vertical))
        self._detector = None

    @property
    def detector(self):
        if self._detector is None:
            edge_dir = str(Path(__file__).resolve().parent.parent.parent / "edge-agent")
            if edge_dir not in sys.path:
                sys.path.insert(0, edge_dir)
            from detector import OnnxDetector
            if self.model_path.exists() and self.model_path.stat().st_size > 100:
                self._detector = OnnxDetector(str(self.model_path))
        return self._detector

    def analyze_frame(self, frame: np.ndarray, conf_thresh: float = 0.4) -> dict[str, Any]:
        """Run real ONNX inference only. Never returns stub/RNG detections."""
        if self.detector is None:
            return {
                "vertical": self.vertical,
                "model_available": False,
                "model_status": "DISABLED",
                "total_detections": 0,
                "alerts": [],
                "detections": [],
            }

        raw = self.detector.detect(frame)
        detections = []
        alerts = []
        for det in raw:
            conf = float(det.get("confidence", 0.0))
            if conf < conf_thresh:
                continue
            class_name = str(det.get("label") or det.get("class_name") or "object")
            is_alert = class_name in self.alert_classes
            is_critical = class_name in self.critical_classes
            obj = {
                "class_name": class_name,
                "confidence": conf,
                "bbox": det.get("bbox", []),
                "is_alert": is_alert,
                "is_critical": is_critical,
                "vertical": self.vertical,
            }
            detections.append(obj)
            if is_alert:
                alerts.append(obj)

        return {
            "vertical": self.vertical,
            "model_available": True,
            "model_path": str(self.model_path),
            "model_status": self.meta.get("status", "unknown"),
            "total_detections": len(detections),
            "alerts": alerts,
            "detections": detections,
        }
