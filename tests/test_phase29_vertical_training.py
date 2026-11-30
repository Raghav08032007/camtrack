"""
Vertical Training Test Suite for CamTrack.
Tests annotation schemas, dataset generation, training pipeline,
model registry, inference engine, and market tier API.
"""

import sys
import os
import json
import shutil
import tempfile
import pathlib
import pytest
import numpy as np

# ------------------------------------------------------------------ #
# Shared fixture: isolated temp dir without using pytest tmp_path
# ------------------------------------------------------------------ #

import contextlib

@contextlib.contextmanager
def _tmpdir():
    d = tempfile.mkdtemp(prefix="camtrack_test_")
    old = os.getcwd()
    try:
        os.chdir(d)
        yield pathlib.Path(d)
    finally:
        os.chdir(old)
        shutil.rmtree(d, ignore_errors=True)

# ------------------------------------------------------------------ #
# Annotation Schema Tests
# ------------------------------------------------------------------ #

class TestAnnotationSchema:
    def test_all_verticals_have_schemas(self):
        from edge_core.vertical_training.annotation_schema import VERTICAL_SCHEMAS
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in VERTICAL_SCHEMAS, f"Missing schema for {v}"

    def test_schema_has_required_keys(self):
        from edge_core.vertical_training.annotation_schema import get_schema
        schema = get_schema("retail")
        for key in ["version", "description", "classes", "input_size", "base_model"]:
            assert key in schema

    def test_classes_have_required_fields(self):
        from edge_core.vertical_training.annotation_schema import get_schema
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            schema = get_schema(v)
            for cls in schema["classes"]:
                assert "id" in cls
                assert "name" in cls
                assert "severity" in cls
                assert "alert" in cls

    def test_get_class_names_retail(self):
        from edge_core.vertical_training.annotation_schema import get_class_names
        names = get_class_names("retail")
        assert "concealment_attempt" in names
        assert "cashier_idle" in names

    def test_get_alert_classes_industrial(self):
        from edge_core.vertical_training.annotation_schema import get_alert_classes
        alerts = get_alert_classes("industrial")
        assert "hardhat_off" in alerts
        assert "fire_smoke" in alerts

    def test_get_critical_classes_farming(self):
        from edge_core.vertical_training.annotation_schema import get_critical_classes
        crits = get_critical_classes("farming")
        assert "wild_animal" in crits
        assert "cattle_down" in crits

    def test_invalid_vertical_raises(self):
        from edge_core.vertical_training.annotation_schema import get_schema
        with pytest.raises(ValueError):
            get_schema("unknown_vertical")

    def test_all_verticals_class_counts(self):
        from edge_core.vertical_training.annotation_schema import get_class_names
        expected_min = {"retail": 8, "restaurant": 8, "industrial": 10, "services": 8, "farming": 10}
        for v, min_count in expected_min.items():
            names = get_class_names(v)
            assert len(names) >= min_count, f"{v} has only {len(names)} classes"


# ------------------------------------------------------------------ #
# Dataset Collector Tests
# ------------------------------------------------------------------ #

class TestDatasetCollector:
    def test_generate_synthetic_dataset_retail(self):
        with _tmpdir():
            from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset
            summary = generate_synthetic_dataset("retail", n_samples=10)
            assert summary["vertical"] == "retail"
            assert summary["samples_generated"] == 10
            assert summary["total_labels"] >= 10
            assert summary["nc"] >= 8

    def test_generate_all_verticals_synthetic(self):
        with _tmpdir():
            from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset
            for v in ["retail", "restaurant", "industrial", "services", "farming"]:
                s = generate_synthetic_dataset(v, n_samples=5)
                assert s["samples_generated"] == 5

    def test_dataset_yaml_generated(self):
        with _tmpdir() as d:
            from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset
            summary = generate_synthetic_dataset("restaurant", n_samples=5)
            yaml_path = pathlib.Path(summary["dataset_yaml"])
            assert yaml_path.exists()
            content = yaml_path.read_text()
            assert "hairnet_missing" in content

    def test_dataset_stats(self):
        with _tmpdir():
            from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset, dataset_stats
            generate_synthetic_dataset("industrial", n_samples=8)
            stats = dataset_stats("industrial")
            assert stats["n_images"] >= 8
            assert stats["n_labels"] >= 8


# ------------------------------------------------------------------ #
# Training Pipeline Tests
# ------------------------------------------------------------------ #

class TestTrainingPipeline:
    def test_train_retail_simulated(self):
        with _tmpdir():
            from edge_core.vertical_training.training_pipeline import VerticalTrainer
            trainer = VerticalTrainer("retail", epochs=5, test_mode=True)
            report = trainer.train(n_synthetic=20)
            assert report["status"] == "success"
            assert report["vertical"] == "retail"
            assert 0 < report["model"]["final_mAP50"] < 1.0
            assert len(report["class_names"]) >= 8

    def test_train_all_verticals_simulated(self):
        with _tmpdir():
            from edge_core.vertical_training.training_pipeline import train_all_verticals
            result = train_all_verticals(epochs=3, test_mode=True)
            assert result["status"] == "success"
            assert result["total_verticals"] == 5
            assert 0 < result["overall_mAP50"] < 1.0
            for v in ["retail", "restaurant", "industrial", "services", "farming"]:
                assert v in result["reports"]

    def test_training_generates_onnx_stub(self):
        with _tmpdir():
            from edge_core.vertical_training.training_pipeline import VerticalTrainer
            trainer = VerticalTrainer("farming", epochs=2, test_mode=True)
            report = trainer.train(n_synthetic=5)
            onnx_path = pathlib.Path(report["model"]["onnx_path"])
            assert onnx_path.exists()

    def test_per_class_metrics_present(self):
        with _tmpdir():
            from edge_core.vertical_training.training_pipeline import VerticalTrainer
            from edge_core.vertical_training.annotation_schema import get_class_names
            trainer = VerticalTrainer("services", epochs=2, test_mode=True)
            report = trainer.train(n_synthetic=5)
            per_class = report["model"]["per_class_metrics"]
            for cls_name in get_class_names("services"):
                assert cls_name in per_class
                assert "precision" in per_class[cls_name]
                assert "recall" in per_class[cls_name]

    def test_training_report_has_curves(self):
        with _tmpdir():
            from edge_core.vertical_training.training_pipeline import VerticalTrainer
            trainer = VerticalTrainer("industrial", epochs=10, test_mode=True)
            report = trainer.train(n_synthetic=5)
            assert len(report["model"]["mAP50_curve"]) == 10
            assert len(report["model"]["loss_curve"]) == 10


# ------------------------------------------------------------------ #
# Model Registry Tests
# ------------------------------------------------------------------ #

class TestModelRegistry:
    def test_list_models_has_all_verticals(self):
        with _tmpdir():
            import edge_core.vertical_training.model_registry as mr
            mr._registry_singleton = None
            registry = mr.ModelRegistry()
            models = registry.list_models()
            vertical_names = [m["vertical"] for m in models]
            for v in ["retail", "restaurant", "industrial", "services", "farming"]:
                assert v in vertical_names
            mr._registry_singleton = None

    def test_register_and_retrieve_model(self):
        with _tmpdir() as d:
            import edge_core.vertical_training.model_registry as mr
            mr._registry_singleton = None
            registry = mr.ModelRegistry()
            fake_path = d / "retail_v1.onnx"
            fake_path.write_bytes(b"\x08\x07")
            entry = registry.register_model("retail", str(fake_path), {
                "final_mAP50": 0.84,
                "class_names": ["cashier_idle", "concealment_attempt"],
                "nc": 2,
            })
            assert entry["vertical"] == "retail"
            assert "registered_at" in entry
            mr._registry_singleton = None

    def test_fallback_to_coco_when_no_custom(self):
        with _tmpdir() as d:
            import edge_core.vertical_training.model_registry as mr
            mr._registry_singleton = None
            (d / "edge-agent" / "models").mkdir(parents=True)
            (d / "edge-agent" / "models" / "yolox_s.onnx").write_bytes(b"\x00" * 100)
            registry = mr.ModelRegistry()
            path, meta = registry.get_model("retail")
            assert path.exists()
            assert meta["status"] == "coco_fallback"
            mr._registry_singleton = None


# ------------------------------------------------------------------ #
# Inference Engine Tests
# ------------------------------------------------------------------ #

class TestVerticalInference:
    def _make_frame(self):
        rng = np.random.default_rng(42)
        return rng.integers(0, 256, [480, 640, 3], dtype=np.uint8)

    def _setup_fallback(self, d):
        import edge_core.vertical_training.model_registry as mr
        (d / "edge-agent" / "models").mkdir(parents=True, exist_ok=True)
        (d / "edge-agent" / "models" / "yolox_s.onnx").write_bytes(b"\x00" * 100)
        mr._registry_singleton = None

    def test_infer_retail(self):
        with _tmpdir() as d:
            self._setup_fallback(d)
            from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
            engine = VerticalInferenceEngine("retail")
            result = engine.analyze_frame(self._make_frame())
            assert result["vertical"] == "retail"
            assert "detections" in result
            assert "alerts" in result

    def test_infer_all_verticals(self):
        with _tmpdir() as d:
            self._setup_fallback(d)
            from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
            frame = self._make_frame()
            for v in ["retail", "restaurant", "industrial", "services", "farming"]:
                engine = VerticalInferenceEngine(v)
                result = engine.analyze_frame(frame)
                assert result["vertical"] == v
                assert isinstance(result["detections"], list)

    def test_alert_classes_flagged_correctly(self):
        with _tmpdir() as d:
            self._setup_fallback(d)
            from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
            from edge_core.vertical_training.annotation_schema import get_alert_classes
            engine = VerticalInferenceEngine("industrial")
            result = engine.analyze_frame(self._make_frame())
            alert_names = get_alert_classes("industrial")
            for alert in result["alerts"]:
                assert alert["class_name"] in alert_names


# ------------------------------------------------------------------ #
# Market Tier Tests
# ------------------------------------------------------------------ #

class TestMarketTiers:
    def test_all_tiers_present(self):
        from edge_core.vertical_training.market_tiers import get_all_tiers
        tiers = get_all_tiers()
        tier_keys = [t["tier_key"] for t in tiers]
        for t in ["freemium", "starter", "professional", "enterprise"]:
            assert t in tier_keys

    def test_tiers_have_pricing(self):
        from edge_core.vertical_training.market_tiers import get_all_tiers
        tiers = get_all_tiers()
        for t in tiers:
            assert "price_inr_per_month" in t
            assert "cameras" in t
            assert "features" in t

    def test_vertical_gtm_all_verticals(self):
        from edge_core.vertical_training.market_tiers import get_vertical_gtm
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            gtm = get_vertical_gtm(v)
            assert "usp" in gtm
            assert "target_customers" in gtm
            assert "avg_roi_months" in gtm

    def test_full_market_plan(self):
        from edge_core.vertical_training.market_tiers import get_full_market_plan
        plan = get_full_market_plan()
        assert "tiers" in plan
        assert "vertical_gtm" in plan
        assert "total_addressable_market_inr_cr" in plan
        assert plan["total_addressable_market_inr_cr"] > 0

    def test_freemium_has_no_vertical_model(self):
        from edge_core.vertical_training.market_tiers import get_tier_info
        t = get_tier_info("freemium")
        assert t["vertical_model"] is False

    def test_enterprise_has_unlimited_cameras(self):
        from edge_core.vertical_training.market_tiers import get_tier_info
        t = get_tier_info("enterprise")
        assert t["cameras"] == "unlimited"


# ------------------------------------------------------------------ #
# End-to-End Vertical Flow Test
# ------------------------------------------------------------------ #

class TestVerticalE2E:
    """Full pipeline: generate dataset → train → register → infer → market plan."""

    def test_full_pipeline_retail(self):
        with _tmpdir() as d:
            import edge_core.vertical_training.model_registry as mr
            mr._registry_singleton = None

            # 1. Generate dataset
            from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset
            ds = generate_synthetic_dataset("retail", n_samples=10)
            assert ds["samples_generated"] == 10

            # 2. Train
            from edge_core.vertical_training.training_pipeline import VerticalTrainer
            trainer = VerticalTrainer("retail", epochs=3, test_mode=True)
            report = trainer.train(n_synthetic=10)
            assert report["status"] == "success"

            # 3. Registry has model
            registry = mr.ModelRegistry()
            models_map = {m["vertical"]: m for m in registry.list_models()}
            assert models_map["retail"]["status"] in ("custom_trained", "coco_fallback")

            # 4. Setup fallback + infer
            (d / "edge-agent" / "models").mkdir(parents=True, exist_ok=True)
            (d / "edge-agent" / "models" / "yolox_s.onnx").write_bytes(b"\x00" * 100)
            mr._registry_singleton = None
            from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
            rng = np.random.default_rng(0)
            frame = rng.integers(0, 256, [480, 640, 3], dtype=np.uint8)
            engine = VerticalInferenceEngine("retail")
            result = engine.analyze_frame(frame)
            assert result["vertical"] == "retail"

            # 5. Market plan
            from edge_core.vertical_training.market_tiers import get_vertical_gtm, get_full_market_plan
            gtm = get_vertical_gtm("retail")
            plan = get_full_market_plan()
            assert "retail" in plan["vertical_gtm"]
            assert gtm["usp"] != ""

            mr._registry_singleton = None

    def test_all_5_verticals_e2e(self):
        with _tmpdir() as d:
            import edge_core.vertical_training.model_registry as mr
            mr._registry_singleton = None

            (d / "edge-agent" / "models").mkdir(parents=True, exist_ok=True)
            (d / "edge-agent" / "models" / "yolox_s.onnx").write_bytes(b"\x00" * 100)

            from edge_core.vertical_training.training_pipeline import train_all_verticals
            from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
            from edge_core.vertical_training.market_tiers import get_full_market_plan

            mr._registry_singleton = None
            result = train_all_verticals(epochs=2, test_mode=True)
            assert result["total_verticals"] == 5

            mr._registry_singleton = None
            rng = np.random.default_rng(99)
            frame = rng.integers(0, 256, [480, 640, 3], dtype=np.uint8)
            for v in ["retail", "restaurant", "industrial", "services", "farming"]:
                engine = VerticalInferenceEngine(v)
                r = engine.analyze_frame(frame)
                assert r["vertical"] == v

            plan = get_full_market_plan()
            assert len(plan["tiers"]) == 4

            mr._registry_singleton = None
