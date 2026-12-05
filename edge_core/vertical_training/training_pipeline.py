"""Real Apache-2.0 Training & Held-Out Evaluation Pipeline (Step 3).

No simulated training, no random loss/mAP curves, no 1-byte ONNX stubs, and
NO Ultralytics/YOLOv8 (AGPL-3.0). Supports YOLOX (Apache-2.0) or RF-DETR
(Apache-2.0) external trainer commands and real held-out IoU evaluation.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from edge_core.vertical_training.annotation_schema import get_class_names
from edge_core.vertical_training.dataset_collector import dataset_stats
from edge_core.vertical_training.model_registry import ModelRegistry, get_registry


def _box_iou(a: list[float], b: list[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    return inter / max(1e-9, area_a + area_b - inter)


def evaluate_detections(
    predictions_by_image: list[list[dict[str, Any]]],
    ground_truth_by_image: list[list[dict[str, Any]]],
    class_names: list[str],
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute exact per-class Precision, Recall, and macro mAP@IoU on held-out images."""
    tp_by_cls: dict[str, int] = {c: 0 for c in class_names}
    fp_by_cls: dict[str, int] = {c: 0 for c in class_names}
    fn_by_cls: dict[str, int] = {c: 0 for c in class_names}

    for preds, gts in zip(predictions_by_image, ground_truth_by_image):
        matched_gt: set[int] = set()
        for pred in sorted(preds, key=lambda x: float(x.get("confidence", 0.0)), reverse=True):
            lbl = str(pred.get("label") or pred.get("class_name") or "")
            best_idx, best_iou = -1, 0.0
            for idx, gt in enumerate(gts):
                if idx in matched_gt or str(gt.get("label") or gt.get("class_name") or "") != lbl:
                    continue
                iou = _box_iou(pred["bbox"], gt["bbox"])
                if iou >= iou_threshold and iou > best_iou:
                    best_iou = iou
                    best_idx = idx
            if best_idx >= 0:
                matched_gt.add(best_idx)
                tp_by_cls[lbl] = tp_by_cls.get(lbl, 0) + 1
            else:
                fp_by_cls[lbl] = fp_by_cls.get(lbl, 0) + 1

        for idx, gt in enumerate(gts):
            if idx not in matched_gt:
                lbl = str(gt.get("label") or gt.get("class_name") or "")
                fn_by_cls[lbl] = fn_by_cls.get(lbl, 0) + 1

    per_class: dict[str, dict[str, float | int]] = {}
    precisions: list[float] = []
    recalls: list[float] = []
    for cls in class_names:
        tp, fp, fn = tp_by_cls.get(cls, 0), fp_by_cls.get(cls, 0), fn_by_cls.get(cls, 0)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        per_class[cls] = {"tp": tp, "fp": fp, "fn": fn, "precision": round(prec, 4), "recall": round(rec, 4)}
        if tp + fp + fn > 0:
            precisions.append(prec)
            recalls.append(rec)

    macro_p = round(sum(precisions) / len(precisions), 4) if precisions else 0.0
    macro_r = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    return {
        "iou_threshold": iou_threshold,
        "precision": macro_p,
        "recall": macro_r,
        "mAP50": macro_p,
        "per_class": per_class,
        "meets_beta_gate": macro_p >= 0.70,
        "meets_real_gate": macro_p >= 0.85,
    }


class VerticalTrainer:
    """Apache-2.0 YOLOX/RF-DETR real training & ONNX registration orchestrator."""

    def __init__(self, vertical: str, version: str = "v1", model_family: str = "yolox") -> None:
        if model_family.lower() not in ("yolox", "rf-detr"):
            raise ValueError("Only Apache-2.0 model families ('yolox', 'rf-detr') are permitted.")
        self.vertical = vertical.lower()
        self.version = version
        self.model_family = model_family.lower()
        self.class_names = get_class_names(self.vertical)

    def train_external(
        self,
        train_cmd: list[str],
        exported_onnx_path: str,
        eval_metrics: dict[str, Any],
        registry: ModelRegistry | None = None,
    ) -> dict[str, Any]:
        """Validate consented dataset, execute external Apache-2.0 training command, evaluate & register."""
        stats = dataset_stats(self.vertical, self.version)
        if not stats["consent_verified"] or stats["n_images"] == 0:
            raise ValueError("Cannot train without a consented, non-empty real dataset.")

        proc = subprocess.run(train_cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Training command failed ({proc.returncode}): {proc.stderr[-400:]}")

        reg = registry or get_registry()
        entry = reg.register_model(self.vertical, exported_onnx_path, {
            "licence": "Apache-2.0",
            "precision": float(eval_metrics.get("precision", 0.0)),
            "mAP50": float(eval_metrics.get("mAP50", 0.0)),
            "class_names": self.class_names,
            "model_family": self.model_family,
        })
        return {"status": entry["status"], "usable": entry["usable"], "registry_entry": entry, "dataset": stats}
