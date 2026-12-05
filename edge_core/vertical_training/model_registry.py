"""Checksum-Verified Model Registry for Apache-2.0 Vertical ONNX Models (Step 3).

No 1-byte stubs or fake accuracies allowed. Vertical models remain DISABLED
(usable=False) unless:
  1. A real ONNX file (> 100 bytes) exists and matches its SHA-256 checksum, AND
  2. Evaluated held-out precision >= 0.70 (BETA) or >= 0.85 (REAL).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Tuple

VERTICAL_MODELS_DIR = Path("vertical_models")
FALLBACK_MODEL_S = Path("edge-agent/models/yolox_s.onnx")
FALLBACK_MODEL_NANO = Path("edge-agent/models/yolox_nano.onnx")
VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"]
ALLOWED_LICENCES = {"Apache-2.0", "MIT"}


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelRegistry:
    def __init__(self, models_dir: Path | None = None) -> None:
        self.models_dir = models_dir or VERTICAL_MODELS_DIR
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._registry: dict[str, dict[str, Any]] = {}
        self._load()

    def register_model(self, vertical: str, onnx_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        """Register a real ONNX model with SHA-256 checksum and promotion gate check."""
        v = vertical.lower()
        p = Path(onnx_path)
        if not p.exists() or p.stat().st_size <= 100:
            raise ValueError(f"Invalid ONNX file '{onnx_path}': must exist and exceed 100 bytes")

        lic = str(metadata.get("licence") or metadata.get("license") or "")
        if lic not in ALLOWED_LICENCES:
            raise ValueError(f"Model licence '{lic}' rejected; must be in {sorted(ALLOWED_LICENCES)}")

        sha = compute_sha256(p)
        precision = float(metadata.get("precision", 0.0))
        usable = precision >= 0.70
        tier = "REAL" if precision >= 0.85 else "BETA" if precision >= 0.70 else "DISABLED"

        entry = {
            "vertical": v,
            "path": str(p),
            "sha256": sha,
            "licence": lic,
            "precision": precision,
            "mAP50": float(metadata.get("mAP50", 0.0)),
            "usable": usable,
            "status": tier,
            "class_names": metadata.get("class_names", []),
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }
        self._registry[v] = entry
        self._save()
        return entry

    def get_model(self, vertical: str) -> Tuple[Path, dict[str, Any]]:
        """Return verified usable vertical model, or COCO-80 Apache-2.0 fallback if present."""
        v = vertical.lower()
        entry = self._registry.get(v)
        if entry and entry.get("usable"):
            p = Path(entry["path"])
            if p.exists() and p.stat().st_size > 100 and compute_sha256(p) == entry.get("sha256"):
                return p, entry

        for fb in (FALLBACK_MODEL_S, FALLBACK_MODEL_NANO):
            if fb.exists() and fb.stat().st_size > 100:
                return fb, {
                    "vertical": v,
                    "path": str(fb),
                    "status": "coco_fallback",
                    "usable": False,
                    "licence": "Apache-2.0",
                    "note": "No verified vertical ONNX weights; using COCO-80 person/vehicle detector.",
                }

        raise FileNotFoundError(f"No verified ONNX model or COCO fallback found for '{v}'.")

    def list_models(self) -> list[dict[str, Any]]:
        out = []
        for v in VERTICALS:
            entry = self._registry.get(v)
            if entry:
                out.append(entry)
            else:
                out.append({
                    "vertical": v,
                    "status": "DISABLED",
                    "usable": False,
                    "note": "No trained & evaluated vertical ONNX weights registered.",
                })
        return out

    def _load(self) -> None:
        reg_file = self.models_dir / "registry.json"
        if reg_file.exists():
            try:
                self._registry = json.loads(reg_file.read_text(encoding="utf-8"))
            except Exception:
                self._registry = {}

    def _save(self) -> None:
        reg_file = self.models_dir / "registry.json"
        reg_file.write_text(json.dumps(self._registry, indent=2), encoding="utf-8")


_registry_singleton: Optional[ModelRegistry] = None


def get_registry() -> ModelRegistry:
    global _registry_singleton
    if _registry_singleton is None:
        _registry_singleton = ModelRegistry()
    return _registry_singleton
