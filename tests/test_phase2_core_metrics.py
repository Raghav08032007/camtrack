"""Phase 2 tests: core detection/tracking metrics API, tenant isolation & real-video eval harness."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from backend.app.extensions import db
from backend.app.models import Event


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_core_detection_metrics_aggregation_and_isolation(client):
    h1 = _register(client, "phase2-m1@example.com")
    h2 = _register(client, "phase2-m2@example.com")

    cam = client.post(
        "/api/cameras",
        headers=h1,
        json={"name": "Entrance Gate", "rtsp_url": "rtsp://127.0.0.1:8554/gate"},
    ).get_json()
    cam_id = cam["id"]
    org_id = cam["organization_id"]

    # Empty camera returns zeros, never fabricated numbers
    empty_res = client.get(f"/api/operational/metrics?camera_id={cam_id}", headers=h1)
    assert empty_res.status_code == 200
    ed = empty_res.get_json()
    assert ed["in_count"] == 0
    assert ed["out_count"] == 0
    assert ed["net_occupancy"] == 0
    assert ed["peak_hour"] is None
    assert ed["total_core_events"] == 0

    now = datetime.now(timezone.utc).replace(tzinfo=None, minute=10, second=0, microsecond=0)
    samples = [
        ("line_cross", "low", now, {"direction": "in"}),
        ("line_cross", "low", now, {"direction": "in"}),
        ("line_cross", "low", now, {"direction": "out"}),
        ("line_cross", "low", now - timedelta(hours=2), {"direction": "in"}),
        ("intrusion", "high", now, {"count": 1}),
        ("after_hours", "high", now, {"count": 1}),
        ("loitering", "medium", now, {"dwell_seconds": 95.0}),
        ("vehicle_gate", "low", now, {"dwell_seconds": 40.0}),
        ("counter_unstaffed", "medium", now, {"unstaffed_seconds": 65.0}),
    ]
    for etype, sev, ts, meta in samples:
        db.session.add(
            Event(
                organization_id=org_id,
                camera_id=cam_id,
                type=etype,
                severity=sev,
                source_uid=str(uuid4()),
                occurred_at=ts,
                meta_json=meta,
            )
        )
    db.session.commit()

    res = client.get(f"/api/operational/metrics?camera_id={cam_id}", headers=h1)
    assert res.status_code == 200
    d = res.get_json()
    assert d["in_count"] == 3
    assert d["out_count"] == 1
    assert d["net_occupancy"] == 2
    assert d["peak_hour"] == now.hour
    assert d["peak_hour_count"] == 3
    assert d["counts_by_type"]["intrusion"] == 1
    assert d["counts_by_type"]["after_hours"] == 1
    assert d["counts_by_type"]["loitering"] == 1
    assert d["counts_by_type"]["vehicle_gate"] == 1
    assert d["counts_by_type"]["counter_unstaffed"] == 1
    assert d["total_core_events"] == 9

    # Tenant isolation
    iso = client.get(f"/api/operational/metrics?camera_id={cam_id}", headers=h2)
    assert iso.status_code == 404


def test_phase2_eval_harness_runs_real_sample_without_fabricating_gt():
    from scripts.eval_phase2_metrics import evaluate_manifest

    report = evaluate_manifest()
    assert report["model"] == "yolox_nano.onnx"
    assert len(report["clips"]) >= 1
    first = report["clips"][0]
    assert first["frames_decoded"] >= 25
    assert first["ground_truth_status"] == "awaiting_ground_truth_labels"
    assert first["precision"] is None
    assert first["recall"] is None
