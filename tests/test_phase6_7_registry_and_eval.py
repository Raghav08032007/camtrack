"""Phase 6 & 7 verification: real-video benchmark artifacts and feature maturity registry integrity."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_real_video_results_artifact_has_measured_metrics():
    results_path = ROOT / "docs" / "test_results.json"
    assert results_path.exists(), "Run scripts/eval_real_video.py to generate docs/test_results.json"
    data = json.loads(results_path.read_text(encoding="utf-8"))
    assert data["frames_decoded"] > 0
    for model_name in ("yolox_nano.onnx", "yolox_s.onnx"):
        m = data["models"][model_name]
        assert m["avg_ms_mean"] > 0
        assert m["fps_mean"] > 0
        assert m["streams_at_5fps"] >= 1
        assert "night_low_luma" in m["hard_cases"]
        assert "low_res" in m["hard_cases"]


def test_feature_registry_endpoint_exposes_valid_maturity_statuses(client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "Gate Org", "name": "Owner", "email": "gate@example.com", "password": "password123"},
    ).get_json()
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    res = client.get("/api/features/registry", headers=h)
    assert res.status_code == 200
    body = res.get_json()
    allowed = {"REAL", "BETA", "EXPERIMENTAL", "DISABLED", "NOT_FEASIBLE"}
    features = body.get("features") or []
    assert len(features) > 0
    for feat in features:
        assert feat.get("status") in allowed
