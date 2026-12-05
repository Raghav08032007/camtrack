"""Step 3: Real Consented Dataset Pipeline, Evaluation, Checksum Registry & Zero-Stub Inference Tests."""

import json
import tempfile
from pathlib import Path
import numpy as np
import pytest


def test_dataset_requires_consent_and_records_sha256(monkeypatch):
    with tempfile.TemporaryDirectory(dir=".", ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        monkeypatch.chdir(tmp_path)
        from edge_core.vertical_training.dataset_collector import (
            dataset_stats,
            export_label_studio_tasks,
            init_dataset_version,
            save_consented_frame,
        )

        with pytest.raises(PermissionError):
            init_dataset_version("industrial", consent_verified=False)

        frame = np.full((120, 160, 3), 100, dtype=np.uint8)
        with pytest.raises(PermissionError):
            save_consented_frame("industrial", frame, [], consent_verified=False)

        saved = save_consented_frame(
            "industrial",
            frame,
            [{"class_id": 0, "cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.3}],
            version="v1",
            camera_id="gate-cam",
            consent_verified=True,
        )
        assert Path(saved["image_path"]).exists()
        assert len(saved["sha256"]) == 64

        stats = dataset_stats("industrial", "v1")
        assert stats["consent_verified"] is True
        assert stats["n_images"] == 1
        assert stats["n_labels"] == 1

        tasks = export_label_studio_tasks("industrial", "v1")
        assert len(tasks) == 1
        assert tasks[0]["predictions"][0]["result"][0]["value"]["rectanglelabels"] == ["hardhat_on"]


def test_evaluate_detections_and_promotion_gates():
    from edge_core.vertical_training.training_pipeline import evaluate_detections

    preds = [[{"label": "hardhat_on", "confidence": 0.9, "bbox": [0.1, 0.1, 0.5, 0.5]}]]
    gts = [[{"label": "hardhat_on", "bbox": [0.1, 0.1, 0.5, 0.5]}]]
    res = evaluate_detections(preds, gts, ["hardhat_on", "hardhat_off"], iou_threshold=0.5)
    assert res["precision"] == 1.0
    assert res["recall"] == 1.0
    assert res["meets_beta_gate"] is True
    assert res["meets_real_gate"] is True


def test_model_registry_checksum_licence_and_disabled_gate():
    from edge_core.vertical_training.model_registry import ModelRegistry

    with tempfile.TemporaryDirectory(dir=".", ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        reg = ModelRegistry(models_dir=tmp_path)
        stub = tmp_path / "stub.onnx"
        stub.write_bytes(b"\x08\x07")
        with pytest.raises(ValueError, match="exceed 100 bytes"):
            reg.register_model("retail", str(stub), {"licence": "Apache-2.0", "precision": 0.9})

        real_file = tmp_path / "retail_v1.onnx"
        real_file.write_bytes(b"ONNX" * 64)
        with pytest.raises(ValueError, match="licence"):
            reg.register_model("retail", str(real_file), {"licence": "AGPL-3.0", "precision": 0.9})

        # Low precision stays DISABLED (usable=False)
        low_entry = reg.register_model("retail", str(real_file), {"licence": "Apache-2.0", "precision": 0.55, "mAP50": 0.50})
        assert low_entry["usable"] is False
        assert low_entry["status"] == "DISABLED"

        # High precision promoted to REAL with SHA-256 checksum
        ok_entry = reg.register_model("retail", str(real_file), {"licence": "Apache-2.0", "precision": 0.88, "mAP50": 0.86})
        assert ok_entry["usable"] is True
        assert ok_entry["status"] == "REAL"
        assert len(ok_entry["sha256"]) == 64


def test_vertical_inference_has_zero_stub_detections():
    from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine

    engine = VerticalInferenceEngine("retail")
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    out = engine.analyze_frame(frame)
    assert out["vertical"] == "retail"
    assert out["detections"] == []
