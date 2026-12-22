"""Phase 5 tests: metric catalogue reliability grades, onboarding quiz recommender, placement check & location templates."""
import base64
import cv2
import numpy as np


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def _dark_b64_frame():
    img = np.full((240, 320, 3), 10, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def test_metric_catalogue_and_quiz_recommender_across_3_business_packs(client):
    reg = _register(client, "phase5-rec@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}

    cat = client.get("/api/verticals/catalogue", headers=h)
    assert cat.status_code == 200
    body = cat.get_json()
    assert len(body["metrics"]) >= 8
    assert len(body["location_templates"]) >= 4
    # Honesty check: no metric claims REAL or BETA without real-footage measurements
    for m in body["metrics"]:
        assert m["reliability_grade"] in ("EXPERIMENTAL", "DISABLED")

    for biz, loc, goals in [
        ("retail", "counter", ["queue_wait", "pos_audit"]),
        ("restaurant", "counter", ["queue_wait", "staff_coverage"]),
        ("industrial", "gate_dock", ["safety_gate", "after_hours"]),
    ]:
        r = client.post(
            "/api/verticals/recommend",
            headers=h,
            json={
                "business_type": biz,
                "camera_location": loc,
                "lighting": "low_light",
                "has_pos_csv": biz != "industrial",
                "goals": goals,
                "location_template_id": "in_tn",
            },
        )
        assert r.status_code == 200
        d = r.get_json()
        assert 5 <= d["recommended_count"] <= 8
        assert len(d["recommended_metrics"]) == d["recommended_count"]
        assert d["location_template"]["language"] == "ta"
        assert any("Low-light" in w for w in d["warnings"])


def test_recommender_runs_camera_placement_check_and_applies_location_template(client):
    reg1 = _register(client, "phase5-loc1@example.com")
    reg2 = _register(client, "phase5-loc2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    h2 = {"Authorization": f"Bearer {reg2['access_token']}"}

    site1 = client.post("/api/sites", headers=h1, json={"name": "Trichy Branch"}).get_json()

    # Upload dark low-res frame -> placement_score < 60 triggers warning
    rec = client.post(
        "/api/verticals/recommend",
        headers=h1,
        json={"business_type": "retail", "image_b64": _dark_b64_frame()},
    )
    assert rec.status_code == 200
    rd = rec.get_json()
    assert rd["placement_check"]["placement_score"] < 60
    assert any("Placement check scored" in w for w in rd["warnings"])

    # Apply location template to org + site1
    tpl_res = client.post(
        "/api/verticals/location-template",
        headers=h1,
        json={"template_id": "global_en", "site_id": site1["id"]},
    )
    assert tpl_res.status_code == 200
    td = tpl_res.get_json()
    assert td["organization"]["quiet_hours_start"] == 21
    assert td["organization"]["quiet_hours_end"] == 7
    assert td["site"]["timezone"] == "UTC"

    # Tenant isolation: org 2 cannot apply location template to org 1's site
    iso = client.post(
        "/api/verticals/location-template",
        headers=h2,
        json={"template_id": "in_tn", "site_id": site1["id"]},
    )
    assert iso.status_code == 404
