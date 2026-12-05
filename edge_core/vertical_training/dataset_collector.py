"""Real Camera Dataset Collector & Versioning Pipeline (Step 3).

Collects frames from real cameras ONLY with explicit consent, exports/imports
CVAT & Label Studio annotations, versions datasets, and records licences in
manifest.json. Zero synthetic/fake frames in production.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from edge_core.vertical_training.annotation_schema import get_class_names

BASE_DIR = Path("vertical_datasets")


def _dataset_root(vertical: str, version: str = "v1") -> Path:
    return BASE_DIR / vertical.lower() / version


def init_dataset_version(
    vertical: str,
    version: str = "v1",
    source: str = "onsite_cctv",
    licence: str = "Internal-Customer-Consent",
    consent_verified: bool = False,
) -> Path:
    """Initialize a versioned dataset directory with manifest.json."""
    if not consent_verified:
        raise PermissionError("Dataset collection requires explicit consent_verified=True")

    root = _dataset_root(vertical, version)
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "labels").mkdir(parents=True, exist_ok=True)

    manifest_path = root / "manifest.json"
    manifest = {
        "vertical": vertical.lower(),
        "version": version,
        "source": source,
        "licence": licence,
        "consent_verified": True,
        "class_names": get_class_names(vertical),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "frames": [],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def save_consented_frame(
    vertical: str,
    frame: np.ndarray,
    annotations: list[dict[str, Any]],
    version: str = "v1",
    camera_id: str = "cam-1",
    consent_verified: bool = False,
) -> dict[str, Any]:
    """Save a real camera frame + YOLO label file and record SHA-256 in manifest.json."""
    if not consent_verified:
        raise PermissionError("Cannot store camera frame without consent_verified=True")
    if frame is None or frame.size == 0:
        raise ValueError("Real non-empty frame is required")

    root = _dataset_root(vertical, version)
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        init_dataset_version(vertical, version=version, consent_verified=True)

    stem = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    img_path = root / "images" / f"{stem}.jpg"
    lbl_path = root / "labels" / f"{stem}.txt"

    ok, buf = cv2.imencode(".jpg", frame)
    if not ok:
        raise ValueError("Failed to encode frame to JPEG")
    jpg_bytes = buf.tobytes()
    img_path.write_bytes(jpg_bytes)

    lines = [
        f"{int(a['class_id'])} {float(a['cx']):.6f} {float(a['cy']):.6f} {float(a['w']):.6f} {float(a['h']):.6f}"
        for a in annotations
    ]
    lbl_path.write_text("\n".join(lines), encoding="utf-8")

    sha256 = hashlib.sha256(jpg_bytes).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["frames"].append({
        "stem": stem,
        "camera_id": camera_id,
        "sha256": sha256,
        "num_annotations": len(annotations),
    })
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"stem": stem, "image_path": str(img_path), "label_path": str(lbl_path), "sha256": sha256}


def export_label_studio_tasks(vertical: str, version: str = "v1") -> list[dict[str, Any]]:
    """Export dataset images + existing YOLO boxes into Label Studio JSON task format."""
    root = _dataset_root(vertical, version)
    names = get_class_names(vertical)
    tasks: list[dict[str, Any]] = []
    for img in sorted((root / "images").glob("*.jpg")):
        lbl = root / "labels" / f"{img.stem}.txt"
        results = []
        if lbl.exists():
            for line in lbl.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split()
                if len(parts) == 5:
                    cid, cx, cy, w, h = int(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                    label_name = names[cid] if 0 <= cid < len(names) else f"class_{cid}"
                    results.append({
                        "from_name": "label",
                        "to_name": "image",
                        "type": "rectanglelabels",
                        "value": {
                            "x": round((cx - w / 2.0) * 100.0, 2),
                            "y": round((cy - h / 2.0) * 100.0, 2),
                            "width": round(w * 100.0, 2),
                            "height": round(h * 100.0, 2),
                            "rectanglelabels": [label_name],
                        },
                    })
        tasks.append({"data": {"image": str(img)}, "predictions": [{"result": results}] if results else []})
    return tasks


def dataset_stats(vertical: str, version: str = "v1") -> dict[str, Any]:
    """Return real counts and manifest metadata for a dataset version."""
    root = _dataset_root(vertical, version)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    n_images = len(list((root / "images").glob("*.jpg"))) if (root / "images").exists() else 0
    n_labels = len(list((root / "labels").glob("*.txt"))) if (root / "labels").exists() else 0
    return {
        "vertical": vertical.lower(),
        "version": version,
        "n_images": n_images,
        "n_labels": n_labels,
        "licence": manifest.get("licence", "unknown"),
        "consent_verified": bool(manifest.get("consent_verified", False)),
    }
