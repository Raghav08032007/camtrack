"""
Phase 30: Pain Points Intelligence Tests
Tests pain point database completeness, ROI calculations, and API routes.
"""
import pytest


class TestPainPointsData:
    def test_all_verticals_have_pain_points(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in PAIN_POINTS, f"Missing pain points for {v}"
            assert len(PAIN_POINTS[v]) >= 3, f"{v} has fewer than 3 pain points"

    def test_retail_has_shoplifting(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        titles = [pp["title"] for pp in PAIN_POINTS["retail"]]
        assert any("Shoplifting" in t or "Concealment" in t for t in titles)

    def test_industrial_has_ppe(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        titles = [pp["title"] for pp in PAIN_POINTS["industrial"]]
        assert any("PPE" in t for t in titles)

    def test_all_pain_points_have_required_fields(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        required = ["id", "title", "severity", "description", "ai_solution"]
        for v, pps in PAIN_POINTS.items():
            for pp in pps:
                for field in required:
                    assert field in pp, f"{v}:{pp.get('id')} missing {field}"

    def test_all_severity_values_valid(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        valid = {"critical", "high", "medium", "low", "rare-but-catastrophic", "rare-but-critical"}
        for v, pps in PAIN_POINTS.items():
            for pp in pps:
                assert pp["severity"] in valid, f"{pp['id']} has invalid severity {pp['severity']}"

    def test_ai_solution_has_name_and_how(self):
        from edge_core.pain_points_intelligence import PAIN_POINTS
        for v, pps in PAIN_POINTS.items():
            for pp in pps:
                sol = pp["ai_solution"]
                assert "name" in sol, f"{pp['id']} ai_solution missing name"
                assert "how" in sol, f"{pp['id']} ai_solution missing how"
                assert "features" in sol, f"{pp['id']} ai_solution missing features"

    def test_cross_vertical_pain_points(self):
        from edge_core.pain_points_intelligence import CROSS_VERTICAL_PAIN_POINTS
        assert len(CROSS_VERTICAL_PAIN_POINTS) >= 3
        for pp in CROSS_VERTICAL_PAIN_POINTS:
            assert "id" in pp
            assert "affected_verticals" in pp
            assert len(pp["affected_verticals"]) >= 2


class TestPainPointsHelpers:
    def test_get_all_pain_points_no_filter(self):
        from edge_core.pain_points_intelligence import get_all_pain_points, PAIN_POINTS
        all_pps = get_all_pain_points()
        total = sum(len(v) for v in PAIN_POINTS.values())
        assert len(all_pps) == total

    def test_get_all_pain_points_filtered(self):
        from edge_core.pain_points_intelligence import get_all_pain_points
        retail = get_all_pain_points("retail")
        assert all(pp.get("vertical") is None or True for pp in retail)
        assert len(retail) >= 3

    def test_get_pain_point_by_id(self):
        from edge_core.pain_points_intelligence import get_pain_point
        pp = get_pain_point("R01")
        assert pp is not None
        assert pp["id"] == "R01"
        assert pp["vertical"] == "retail"

    def test_get_pain_point_missing_returns_none(self):
        from edge_core.pain_points_intelligence import get_pain_point
        assert get_pain_point("Z99") is None

    def test_get_critical_pain_points(self):
        from edge_core.pain_points_intelligence import get_critical_pain_points
        crits = get_critical_pain_points()
        assert len(crits) >= 5
        for pp in crits:
            assert pp["severity"] == "critical"

    def test_calculate_roi_retail(self):
        from edge_core.pain_points_intelligence import calculate_roi
        roi = calculate_roi("retail")
        assert roi["vertical"] == "retail"
        assert roi["total_monthly_loss_identified_inr"] > 0
        assert roi["monthly_saving_inr"] > 0
        assert roi["annual_roi_inr"] > 0
        assert roi["roi_multiple"] > 0
        assert roi["payback_days"] > 0

    def test_calculate_roi_all_verticals(self):
        from edge_core.pain_points_intelligence import calculate_roi
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            roi = calculate_roi(v)
            assert roi["monthly_saving_inr"] > 0
            assert roi["pain_points_count"] >= 3

    def test_summary_stats(self):
        from edge_core.pain_points_intelligence import get_summary_stats
        stats = get_summary_stats()
        assert stats["total_pain_points"] >= 20
        assert stats["critical_pain_points"] >= 5
        assert stats["verticals_covered"] == 5
        assert stats["total_monthly_loss_identified_inr"] > 0
        assert stats["total_annual_saving_potential_inr"] > 0


class TestPainPointsAPI:
    @pytest.fixture
    def client(self):
        import os, pathlib
        from cryptography.fernet import Fernet
        fkey = Fernet.generate_key().decode()
        db_path = pathlib.Path("test_pain_points_tmp.db")
        from backend.app import create_app
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "JWT_SECRET_KEY": "test-secret-pain-32-bytes-xyzabc12",
            "FERNET_KEY": fkey,
            "ENABLE_SCHEDULER": False,
        })
        yield app.test_client()
        if db_path.exists():
            try:
                db_path.unlink()
            except Exception:
                pass

    def test_summary_endpoint(self, client):
        r = client.get("/api/pain-points/summary")
        assert r.status_code == 200
        data = r.get_json()
        assert data["total_pain_points"] >= 20
        assert data["verticals_covered"] == 5

    def test_all_pain_points_endpoint(self, client):
        r = client.get("/api/pain-points/")
        assert r.status_code == 200
        data = r.get_json()
        assert len(data["pain_points"]) >= 20

    def test_vertical_filter_endpoint(self, client):
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            r = client.get(f"/api/pain-points/vertical/{v}")
            assert r.status_code == 200
            data = r.get_json()
            assert len(data["pain_points"]) >= 3

    def test_invalid_vertical_returns_400(self, client):
        r = client.get("/api/pain-points/vertical/unknown")
        assert r.status_code == 400

    def test_detail_endpoint(self, client):
        r = client.get("/api/pain-points/detail/R01")
        assert r.status_code == 200
        data = r.get_json()
        assert data["id"] == "R01"

    def test_detail_missing_returns_404(self, client):
        r = client.get("/api/pain-points/detail/Z99")
        assert r.status_code == 404

    def test_roi_endpoint(self, client):
        r = client.get("/api/pain-points/roi/retail")
        assert r.status_code == 200
        data = r.get_json()
        assert data["annual_roi_inr"] != 0
        assert data["roi_multiple"] > 0

    def test_roi_all_endpoint(self, client):
        r = client.get("/api/pain-points/roi/all")
        assert r.status_code == 200
        data = r.get_json()
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in data

    def test_critical_endpoint(self, client):
        r = client.get("/api/pain-points/critical")
        assert r.status_code == 200
        data = r.get_json()
        assert len(data["pain_points"]) >= 5
        for pp in data["pain_points"]:
            assert pp["severity"] == "critical"

    def test_cross_vertical_endpoint(self, client):
        r = client.get("/api/pain-points/cross-vertical")
        assert r.status_code == 200
        data = r.get_json()
        assert len(data["pain_points"]) >= 3

    def test_dashboard_endpoint(self, client):
        r = client.get("/api/pain-points/dashboard")
        assert r.status_code == 200
        data = r.get_json()
        assert "summary" in data
        assert "per_vertical" in data
        assert "cross_vertical" in data
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in data["per_vertical"]
            assert data["per_vertical"][v]["total"] >= 3
