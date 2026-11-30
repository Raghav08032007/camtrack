"""
Model Registry for CamTrack Vertical-Specific ONNX Models.

Priority chain per vertical:
  1. vertical_models/<vertical>_v<latest>.onnx  (custom-trained)
  2. edge-agent/models/yolox_s.onnx              (COCO-80 fallback)
  3. edge-agent/models/yolox_nano.onnx           (last-resort nano)

Usage:
    from edge_core.vertical_training.model_registry import ModelRegistry
    reg = ModelRegistry()
    path, meta = reg.get_model("retail")
"""

import os
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Tuple

from edge_core.vertical_training.annotation_schema import get_schema, get_class_names

logger = logging.getLogger(__name__)

VERTICAL_MODELS_DIR = Path("vertical_models")
FALLBACK_MODEL_S    = Path("edge-agent/models/yolox_s.onnx")
FALLBACK_MODEL_NANO = Path("edge-agent/models/yolox_nano.onnx")

VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"]


class ModelRegistry:
    def __init__(self):
        VERTICAL_MODELS_DIR.mkdir(parents=True, exist_ok=True)
        self._registry: dict[str, dict] = {}
        self._scan()

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def get_model(self, vertical: str) -> Tuple[Path, dict]:
        """
        Return (onnx_path, metadata) for the best model for a vertical.
        Falls back to COCO-80 yolox_s if no custom model exists.
        """
        v = vertical.lower()
        entry = self._registry.get(v)
        if entry:
            return Path(entry["path"]), entry

        # Fallback
        if FALLBACK_MODEL_S.exists():
            meta = self._coco_meta(v, str(FALLBACK_MODEL_S))
            return FALLBACK_MODEL_S, meta

        if FALLBACK_MODEL_NANO.exists():
            meta = self._coco_meta(v, str(FALLBACK_MODEL_NANO))
            return FALLBACK_MODEL_NANO, meta

        raise FileNotFoundError(
            f"No ONNX model found for vertical '{v}' and no COCO fallback available."
        )

    def register_model(self, vertical: str, onnx_path: str, metadata: dict) -> dict:
        """
        Register a newly-trained ONNX model for a vertical.
        metadata should include: accuracy, classes, trained_on, training_samples
        """
        v = vertical.lower()
        entry = {
            "vertical": v,
            "path": onnx_path,
            "registered_at": datetime.utcnow().isoformat(),
            **metadata,
        }
        self._registry[v] = entry
        self._save_registry()
        logger.info(f"[ModelRegistry] Registered model for {v}: {onnx_path}")
        return entry

    def list_models(self) -> list[dict]:
        """Return all registered models."""
        result = []
        for v in VERTICALS:
            entry = self._registry.get(v)
            if entry:
                result.append({**entry, "status": "custom_trained"})
            else:
                fallback = str(FALLBACK_MODEL_S) if FALLBACK_MODEL_S.exists() else str(FALLBACK_MODEL_NANO)
                result.append({
                    "vertical": v,
                    "path": fallback,
                    "status": "coco_fallback",
                    "classes": 80,
                    "note": "Custom model not yet trained. Using COCO-80 general detector.",
                })
        return result

    def get_class_names(self, vertical: str) -> list[str]:
        """Return class names for a vertical's current model."""
        entry = self._registry.get(vertical.lower())
        if entry and "class_names" in entry:
            return entry["class_names"]
        # If using fallback COCO-80 model, return vertical-specific names anyway
        # (the PTA analyzer maps them via Gemini VLM)
        return get_class_names(vertical)

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #

    def _scan(self):
        """Scan VERTICAL_MODELS_DIR for existing .onnx files and load registry.json."""
        reg_file = VERTICAL_MODELS_DIR / "registry.json"
        if reg_file.exists():
            try:
                self._registry = json.loads(reg_file.read_text())
            except Exception:
                self._registry = {}

        # Also auto-discover any .onnx files not in registry
        for onnx in VERTICAL_MODELS_DIR.glob("*.onnx"):
            for v in VERTICALS:
                if onnx.stem.startswith(v) and v not in self._registry:
                    self._registry[v] = {
                        "vertical": v,
                        "path": str(onnx),
                        "registered_at": datetime.utcnow().isoformat(),
                        "status": "auto_discovered",
                    }
        self._save_registry()

    def _save_registry(self):
        reg_file = VERTICAL_MODELS_DIR / "registry.json"
        reg_file.write_text(json.dumps(self._registry, indent=2))

    @staticmethod
    def _coco_meta(vertical: str, path: str) -> dict:
        return {
            "vertical": vertical,
            "path": path,
            "status": "coco_fallback",
            "classes": 80,
            "class_names": [f"coco_class_{i}" for i in range(80)],
            "note": "Fallback COCO-80 general detector. Train vertical model for specialised detection.",
        }


# Module-level singleton
_registry_singleton: Optional[ModelRegistry] = None


def get_registry() -> ModelRegistry:
    global _registry_singleton
    if _registry_singleton is None:
        _registry_singleton = ModelRegistry()
    return _registry_singleton
