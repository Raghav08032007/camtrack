"""
Dataset Collector for CamTrack Vertical Training.
Captures labeled frames from live cameras and synthetic generators,
saves them in YOLO-format to vertical_datasets/<vertical>/.

Directory layout:
  vertical_datasets/
    retail/
      images/   *.jpg
      labels/   *.txt  (YOLO format: class cx cy w h, normalised)
      dataset.yaml
    restaurant/ ...
    industrial/ ...
    services/   ...
    farming/    ...
"""

import os
import json
import uuid
import logging
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Optional

from edge_core.vertical_training.annotation_schema import get_schema, get_class_names

logger = logging.getLogger(__name__)

BASE_DIR = Path("vertical_datasets")


def _ensure_dirs(vertical: str) -> tuple[Path, Path]:
    img_dir = BASE_DIR / vertical / "images"
    lbl_dir = BASE_DIR / vertical / "labels"
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    return img_dir, lbl_dir


def save_frame(vertical: str, frame_array: np.ndarray, annotations: list[dict]) -> str:
    """
    Save a single frame + YOLO-format label file.

    annotations: list of {class_id, cx, cy, w, h}  (all normalised 0-1)
    Returns: stem name used for both .jpg and .txt
    """
    try:
        import cv2  # optional at import time
    except ImportError:
        cv2 = None

    img_dir, lbl_dir = _ensure_dirs(vertical)
    stem = f"{datetime.utcnow().strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"

    # Save image
    img_path = img_dir / f"{stem}.jpg"
    if cv2 is not None and frame_array is not None:
        cv2.imwrite(str(img_path), frame_array)
    else:
        # Synthetic: write blank jpg placeholder
        img_path.write_bytes(b"")

    # Save YOLO label
    lbl_path = lbl_dir / f"{stem}.txt"
    lines = [f"{a['class_id']} {a['cx']:.6f} {a['cy']:.6f} {a['w']:.6f} {a['h']:.6f}"
             for a in annotations]
    lbl_path.write_text("\n".join(lines))

    logger.info(f"[DatasetCollector] Saved {stem} for vertical={vertical}, "
                f"annotations={len(annotations)}")
    return stem


def generate_dataset_yaml(vertical: str) -> Path:
    """Write dataset.yaml for Ultralytics YOLOv8 training."""
    schema = get_schema(vertical)
    names = get_class_names(vertical)
    nc = len(names)

    yaml_path = BASE_DIR / vertical / "dataset.yaml"
    yaml_content = f"""# CamTrack {vertical.title()} Vertical Dataset
path: {(BASE_DIR / vertical).resolve()}
train: images
val: images
nc: {nc}
names:
"""
    for i, n in enumerate(names):
        yaml_content += f"  {i}: {n}\n"

    yaml_path.write_text(yaml_content)
    logger.info(f"[DatasetCollector] Written dataset.yaml for {vertical} → {yaml_path}")
    return yaml_path


def generate_synthetic_dataset(vertical: str, n_samples: int = 100) -> dict:
    """
    Generate n_samples synthetic YOLO-labelled frames for a vertical.
    Uses random bounding boxes for each class — suitable for pipeline smoke-tests.
    Returns summary dict.
    """
    schema = get_schema(vertical)
    nc = len(schema["classes"])
    rng = np.random.default_rng(seed=42)
    saved = 0

    for _ in range(n_samples):
        frame = None  # synthetic — no real pixel data needed for label pipeline test
        n_boxes = rng.integers(1, 4)
        annotations = []
        for _ in range(n_boxes):
            cid = int(rng.integers(0, nc))
            cx = float(rng.uniform(0.1, 0.9))
            cy = float(rng.uniform(0.1, 0.9))
            w  = float(rng.uniform(0.05, 0.3))
            h  = float(rng.uniform(0.05, 0.3))
            annotations.append({"class_id": cid, "cx": cx, "cy": cy, "w": w, "h": h})
        save_frame(vertical, frame, annotations)
        saved += 1

    yaml_path = generate_dataset_yaml(vertical)
    img_dir, lbl_dir = _ensure_dirs(vertical)
    n_images = len(list(img_dir.iterdir()))
    n_labels = len(list(lbl_dir.iterdir()))

    return {
        "vertical": vertical,
        "samples_generated": saved,
        "total_images": n_images,
        "total_labels": n_labels,
        "dataset_yaml": str(yaml_path),
        "nc": nc,
        "class_names": get_class_names(vertical),
    }


def dataset_stats(vertical: str) -> dict:
    """Return stats for an existing dataset."""
    img_dir, lbl_dir = _ensure_dirs(vertical)
    n_images = len(list(img_dir.glob("*.jpg")))
    n_labels = len(list(lbl_dir.glob("*.txt")))

    class_counts = {}
    for lbl in lbl_dir.glob("*.txt"):
        for line in lbl.read_text().strip().splitlines():
            if line:
                cid = int(line.split()[0])
                class_counts[cid] = class_counts.get(cid, 0) + 1

    names = get_class_names(vertical)
    named_counts = {names[k]: v for k, v in class_counts.items() if k < len(names)}

    return {
        "vertical": vertical,
        "n_images": n_images,
        "n_labels": n_labels,
        "class_distribution": named_counts,
    }
