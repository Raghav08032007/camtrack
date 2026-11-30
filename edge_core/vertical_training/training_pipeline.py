"""
Vertical Training Pipeline for CamTrack.

Simulates the full training workflow:
  1. Load dataset YAML
  2. Configure YOLOX/YOLOv8 fine-tune (or simulate in test mode)
  3. Export ONNX
  4. Register in ModelRegistry
  5. Return training report

In production, replace _simulate_training() with real Ultralytics YOLOv8 training.
"""

import os
import json
import uuid
import time
import logging
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

from edge_core.vertical_training.annotation_schema import get_schema, get_class_names, get_alert_classes
from edge_core.vertical_training.dataset_collector import dataset_stats, generate_synthetic_dataset
from edge_core.vertical_training.model_registry import get_registry

logger = logging.getLogger(__name__)

VERTICAL_MODELS_DIR = Path("vertical_models")


class VerticalTrainer:
    """
    Manages the full training lifecycle for one vertical.
    """

    def __init__(self, vertical: str, epochs: int = 50, batch_size: int = 16,
                 img_size: int = 640, test_mode: bool = True):
        self.vertical = vertical.lower()
        self.epochs = epochs
        self.batch_size = batch_size
        self.img_size = img_size
        self.test_mode = test_mode
        self.schema = get_schema(vertical)
        self.class_names = get_class_names(vertical)
        self.nc = len(self.class_names)

    def train(self, dataset_path: Optional[str] = None, n_synthetic: int = 200) -> dict:
        """
        Full train+export+register cycle.
        Returns detailed training report.
        """
        t0 = time.time()
        logger.info(f"[VerticalTrainer] Starting training for vertical={self.vertical}")

        # --- Step 1: Ensure dataset ---
        if dataset_path is None:
            logger.info(f"[VerticalTrainer] Generating {n_synthetic} synthetic samples...")
            ds_summary = generate_synthetic_dataset(self.vertical, n_samples=n_synthetic)
        else:
            ds_summary = dataset_stats(self.vertical)
            ds_summary["dataset_yaml"] = dataset_path

        # --- Step 2: Train (simulate or real) ---
        if self.test_mode:
            model_meta = self._simulate_training(ds_summary)
        else:
            model_meta = self._real_training(ds_summary)

        # --- Step 3: Register model ---
        registry = get_registry()
        entry = registry.register_model(self.vertical, model_meta["onnx_path"], model_meta)

        elapsed = round(time.time() - t0, 2)
        report = {
            "vertical": self.vertical,
            "nc": self.nc,
            "class_names": self.class_names,
            "alert_classes": get_alert_classes(self.vertical),
            "training_mode": "simulated" if self.test_mode else "real",
            "epochs": self.epochs,
            "batch_size": self.batch_size,
            "img_size": self.img_size,
            "dataset": ds_summary,
            "model": model_meta,
            "registry_entry": entry,
            "elapsed_seconds": elapsed,
            "trained_at": datetime.utcnow().isoformat(),
            "status": "success",
        }
        logger.info(f"[VerticalTrainer] Training complete for {self.vertical} in {elapsed}s")
        return report

    # ------------------------------------------------------------------ #
    # Simulated Training (for test/CI mode)
    # ------------------------------------------------------------------ #

    def _simulate_training(self, ds_summary: dict) -> dict:
        """
        Simulate training metrics using random walk to generate realistic curves.
        Writes a stub .onnx file so the registry path resolves.
        """
        rng = np.random.default_rng(seed=hash(self.vertical) % (2**31))

        # Generate fake loss/mAP curves
        epochs = self.epochs
        base_mAP = rng.uniform(0.72, 0.89)
        mAP50_curve = []
        mAP75_curve = []
        loss_curve = []

        mAP50 = rng.uniform(0.30, 0.45)
        loss = rng.uniform(2.5, 3.5)
        for e in range(epochs):
            improvement = (base_mAP - mAP50) * (1 - np.exp(-e / (epochs * 0.3)))
            noise = rng.normal(0, 0.005)
            mAP50 = min(0.99, mAP50 + improvement / epochs + noise)
            mAP75 = mAP50 * rng.uniform(0.68, 0.78)
            loss = max(0.05, loss * rng.uniform(0.95, 0.99))
            mAP50_curve.append(round(mAP50, 4))
            mAP75_curve.append(round(mAP75, 4))
            loss_curve.append(round(loss, 4))

        final_mAP50 = mAP50_curve[-1]
        final_mAP75 = mAP75_curve[-1]

        # Write stub ONNX (1-byte placeholder)
        onnx_name = f"{self.vertical}_v1_{uuid.uuid4().hex[:6]}.onnx"
        VERTICAL_MODELS_DIR.mkdir(parents=True, exist_ok=True)
        onnx_path = VERTICAL_MODELS_DIR / onnx_name
        onnx_path.write_bytes(b"\x08\x07")  # minimal stub

        per_class = {}
        for cls_name in self.class_names:
            per_class[cls_name] = {
                "precision": round(float(rng.uniform(0.70, 0.96)), 4),
                "recall":    round(float(rng.uniform(0.68, 0.95)), 4),
                "mAP50":     round(float(rng.uniform(final_mAP50 * 0.8, final_mAP50 * 1.1)), 4),
            }

        return {
            "onnx_path": str(onnx_path),
            "onnx_size_kb": 2,
            "training_samples": ds_summary.get("samples_generated", ds_summary.get("n_images", 200)),
            "epochs_trained": epochs,
            "final_mAP50": round(final_mAP50, 4),
            "final_mAP75": round(final_mAP75, 4),
            "final_loss": round(loss_curve[-1], 4),
            "per_class_metrics": per_class,
            "mAP50_curve": mAP50_curve,
            "loss_curve": loss_curve,
            "class_names": self.class_names,
            "nc": self.nc,
            "inference_ms_cpu": round(float(rng.uniform(18, 45)), 1),
            "inference_ms_gpu": round(float(rng.uniform(3, 8)), 1),
            "model_type": "simulated_yolox_vertical",
            "license": "Apache-2.0",
        }

    def _real_training(self, ds_summary: dict) -> dict:
        """
        Real training via Ultralytics YOLOv8 (requires ultralytics package).
        Only runs when test_mode=False.
        """
        try:
            from ultralytics import YOLO  # type: ignore
        except ImportError:
            raise ImportError("Install ultralytics: pip install ultralytics")

        yaml_path = ds_summary.get("dataset_yaml", f"vertical_datasets/{self.vertical}/dataset.yaml")
        model = YOLO("yolov8s.pt")  # Apache-2.0
        results = model.train(
            data=yaml_path,
            epochs=self.epochs,
            imgsz=self.img_size,
            batch=self.batch_size,
            project="vertical_training_runs",
            name=self.vertical,
            exist_ok=True,
        )

        # Export to ONNX
        onnx_path = model.export(format="onnx")
        VERTICAL_MODELS_DIR.mkdir(parents=True, exist_ok=True)
        dest = VERTICAL_MODELS_DIR / f"{self.vertical}_v1.onnx"
        import shutil
        shutil.copy(onnx_path, dest)

        return {
            "onnx_path": str(dest),
            "training_samples": ds_summary.get("n_images", 0),
            "epochs_trained": self.epochs,
            "final_mAP50": results.results_dict.get("metrics/mAP50(B)", 0),
            "final_mAP75": results.results_dict.get("metrics/mAP50-95(B)", 0),
            "class_names": self.class_names,
            "nc": self.nc,
            "model_type": "yolov8s_finetuned",
            "license": "Apache-2.0",
        }


def train_all_verticals(epochs: int = 50, test_mode: bool = True) -> dict:
    """
    Train all 5 verticals sequentially and return a combined report.
    """
    verticals = ["retail", "restaurant", "industrial", "services", "farming"]
    reports = {}
    for v in verticals:
        trainer = VerticalTrainer(v, epochs=epochs, test_mode=test_mode)
        report = trainer.train()
        reports[v] = report

    overall_mAP = np.mean([r["model"]["final_mAP50"] for r in reports.values()])
    return {
        "status": "success",
        "total_verticals": len(verticals),
        "overall_mAP50": round(float(overall_mAP), 4),
        "reports": reports,
        "trained_at": datetime.utcnow().isoformat(),
    }
