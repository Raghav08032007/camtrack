"""
Phase 31: Worker Efficiency Intelligence Tests
Tests headcount tracking, per-worker KPIs, shift reports,
alert rules, prompt monitoring, and API endpoints.
"""
import pytest
import numpy as np


# ================================================================
# ENGINE TESTS
# ================================================================

class TestEfficiencyConfig:
    def test_all_verticals_configured(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in VERTICAL_EFFICIENCY_CONFIG

    def test_each_vertical_has_roles_metrics_alerts(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        for v, cfg in VERTICAL_EFFICIENCY_CONFIG.items():
            assert "worker_roles"  in cfg, f"{v} missing worker_roles"
            assert "metrics"       in cfg, f"{v} missing metrics"
            assert "alert_rules"   in cfg, f"{v} missing alert_rules"
            assert len(cfg["worker_roles"]) >= 3
            assert len(cfg["metrics"])      >= 5
            assert len(cfg["alert_rules"])  >= 3

    def test_each_metric_has_good_poor(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        for v, cfg in VERTICAL_EFFICIENCY_CONFIG.items():
            for key, m in cfg["metrics"].items():
                assert "good" in m, f"{v}.{key} missing 'good'"
                assert "poor" in m, f"{v}.{key} missing 'poor'"
                assert "unit" in m, f"{v}.{key} missing 'unit'"

    def test_restaurant_has_dish_and_table_metrics(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        metrics = VERTICAL_EFFICIENCY_CONFIG["restaurant"]["metrics"]
        assert "dishes_served_per_hour"    in metrics
        assert "dishes_prepared_per_hour"  in metrics
        assert "table_unattended_minutes"  in metrics
        assert "table_wait_time_minutes"   in metrics

    def test_industrial_has_ppe_and_output(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        metrics = VERTICAL_EFFICIENCY_CONFIG["industrial"]["metrics"]
        assert "ppe_compliance_pct"   in metrics
        assert "units_produced_per_hour" in metrics
        assert "defect_rate_pct"      in metrics

    def test_farming_has_harvest_and_coverage(self):
        from edge_core.worker_efficiency import VERTICAL_EFFICIENCY_CONFIG
        metrics = VERTICAL_EFFICIENCY_CONFIG["farming"]["metrics"]
        assert "area_harvested_per_hour_sqm" in metrics
        assert "irrigation_coverage_pct"     in metrics
        assert "ppe_sprayer_compliance_pct"  in metrics


class TestHeadcount:
    def test_headcount_sums_correctly(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            engine = WorkerEfficiencyEngine(v)
            hc = engine.get_headcount(10)
            assert hc["total_registered"] == 10
            assert 0 <= hc["coverage_pct"] <= 100

    def test_headcount_no_negative_values(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            engine = WorkerEfficiencyEngine(v)
            hc = engine.get_headcount(15)
            for key in ["present", "active", "on_break", "idle", "absent"]:
                assert hc[key] >= 0, f"{v}.{key} is negative"


class TestWorkerMetrics:
    def test_worker_metrics_has_required_keys(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("restaurant")
        wm = engine.get_worker_metrics("W001", "waiter")
        assert "worker_id"         in wm
        assert "role"              in wm
        assert "metrics"           in wm
        assert "efficiency_score"  in wm
        assert "grade"             in wm
        assert "alerts"            in wm

    def test_efficiency_score_in_range(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            engine = WorkerEfficiencyEngine(v)
            for i in range(5):
                wm = engine.get_worker_metrics(f"W{i:03d}")
                assert 0 <= wm["efficiency_score"] <= 100, f"{v} score out of range"

    def test_grade_matches_score(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("retail")
        wm = engine.get_worker_metrics("W001")
        score = wm["efficiency_score"]
        grade = wm["grade"]
        if score >= 90:
            assert "Excellent" in grade
        elif score >= 80:
            assert "Good" in grade
        elif score < 60:
            assert "Needs Improvement" in grade or "Below" in grade

    def test_all_vertical_worker_metrics(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            engine = WorkerEfficiencyEngine(v)
            wm = engine.get_worker_metrics("W001")
            assert len(wm["metrics"]) >= 5


class TestShiftReport:
    def test_shift_report_structure(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("restaurant")
        report = engine.get_shift_report(n_workers=5)
        for key in ["vertical", "shift", "headcount", "team_efficiency_score",
                    "workers", "total_alerts", "critical_alerts", "recommendations", "kpi_summary"]:
            assert key in report, f"Missing key: {key}"

    def test_shift_report_all_verticals(self):
        from edge_core.worker_efficiency import get_full_shift_report
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            report = get_full_shift_report(v, n_workers=8)
            assert report["vertical"] == v
            assert len(report["workers"]) > 0
            assert 0 <= report["team_efficiency_score"] <= 100

    def test_kpi_summary_has_values(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("restaurant")
        report = engine.get_shift_report(n_workers=5)
        kpi = report["kpi_summary"]
        assert len(kpi) >= 2
        for key, val in kpi.items():
            assert "avg" in val
            assert "unit" in val

    def test_top_and_low_performer_set(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("industrial")
        report = engine.get_shift_report(n_workers=6)
        assert report["top_performer"] is not None
        assert report["low_performer"] is not None
        assert report["top_performer"]["efficiency_score"] >= report["low_performer"]["efficiency_score"]

    def test_recommendations_non_empty(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("retail")
        report = engine.get_shift_report(n_workers=5)
        assert len(report["recommendations"]) >= 1

    def test_all_verticals_efficiency_summary(self):
        from edge_core.worker_efficiency import get_all_verticals_efficiency
        result = get_all_verticals_efficiency(n_workers=5)
        assert len(result) == 5
        for v, data in result.items():
            assert "team_efficiency_score" in data
            assert "headcount" in data
            assert "kpi_summary" in data


class TestPromptMonitor:
    def setup_method(self):
        # Clear prompts between tests
        from edge_core.worker_efficiency import PromptMonitor
        PromptMonitor._active_prompts.clear()

    def test_add_and_list_prompt(self):
        from edge_core.worker_efficiency import PromptMonitor
        pid = PromptMonitor.add_prompt("restaurant", "Alert me if any table is unattended for >5 minutes")
        prompts = PromptMonitor.list_prompts("restaurant")
        assert any(p["id"] == pid for p in prompts)

    def test_remove_prompt(self):
        from edge_core.worker_efficiency import PromptMonitor
        pid = PromptMonitor.add_prompt("retail", "Alert if cashier is idle")
        ok  = PromptMonitor.remove_prompt(pid)
        assert ok
        assert PromptMonitor.remove_prompt(pid) is False

    def test_evaluate_custom_prompt_restaurant(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        engine = WorkerEfficiencyEngine("restaurant")
        result = engine.evaluate_custom_prompt("Alert me when a table is waiting more than 5 minutes")
        assert "findings" in result
        assert "actions"  in result
        assert "alert_level" in result
        assert len(result["findings"]) >= 1

    def test_evaluate_prompt_all_verticals(self):
        from edge_core.worker_efficiency import WorkerEfficiencyEngine
        prompts = {
            "restaurant":  "Are any chefs underperforming on dish output?",
            "retail":      "Are any cashiers idle right now?",
            "industrial":  "Check PPE compliance on the shop floor",
            "services":    "Any zones unpatrolled in the last 30 minutes?",
            "farming":     "Are any workers idle in the harvest zone?",
        }
        for v, p in prompts.items():
            engine = WorkerEfficiencyEngine(v)
            result = engine.evaluate_custom_prompt(p)
            assert result["vertical"] == v
            assert len(result["findings"]) >= 1
            assert result["confidence"] > 0

    def test_evaluate_all_registered_prompts(self):
        from edge_core.worker_efficiency import PromptMonitor
        PromptMonitor.add_prompt("restaurant", "Watch for unattended tables")
        PromptMonitor.add_prompt("restaurant", "Monitor chef dish output rate")
        results = PromptMonitor.evaluate_all("restaurant")
        assert len(results) == 2


# ================================================================
# API TESTS
# ================================================================

class TestEfficiencyAPI:
    @pytest.fixture
    def client(self):
        import os
        from cryptography.fernet import Fernet
        from backend.app import create_app
        app = create_app({
            "TESTING":                 True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "JWT_SECRET_KEY":          "efficiency-test-key-at-least-32bytes!",
            "FERNET_KEY":              Fernet.generate_key().decode(),
            "ENABLE_SCHEDULER":        False,
        })
        return app.test_client()

    def test_config_endpoint(self, client):
        r = client.get("/api/efficiency/config/restaurant")
        assert r.status_code == 200
        data = r.get_json()
        assert "worker_roles" in data
        assert "metrics"      in data

    def test_all_config_endpoint(self, client):
        r = client.get("/api/efficiency/config")
        assert r.status_code == 200
        data = r.get_json()
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in data

    def test_headcount_endpoint(self, client):
        r = client.post("/api/efficiency/headcount/restaurant",
                        json={"total_workers": 12}, content_type="application/json")
        assert r.status_code == 200
        data = r.get_json()
        assert data["total_registered"] == 12
        assert 0 <= data["coverage_pct"] <= 100

    def test_shift_report_endpoint(self, client):
        r = client.post("/api/efficiency/shift/retail",
                        json={"n_workers": 8, "shift": "morning"}, content_type="application/json")
        assert r.status_code == 200
        data = r.get_json()
        assert data["vertical"] == "retail"
        assert "team_efficiency_score" in data
        assert len(data["workers"]) > 0

    def test_shift_all_endpoint(self, client):
        r = client.get("/api/efficiency/shift-all?n_workers=5")
        assert r.status_code == 200
        data = r.get_json()
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in data

    def test_alerts_endpoint(self, client):
        r = client.get("/api/efficiency/alerts/industrial?n_workers=8")
        assert r.status_code == 200
        data = r.get_json()
        assert "total_alerts" in data
        assert "critical_alerts" in data

    def test_alerts_all_endpoint(self, client):
        r = client.get("/api/efficiency/alerts-all?n_workers=5")
        assert r.status_code == 200
        data = r.get_json()
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            assert v in data

    def test_prompt_add_endpoint(self, client):
        r = client.post("/api/efficiency/prompt/add", json={
            "vertical": "restaurant",
            "prompt":   "Alert me when a table waits more than 5 minutes without a waiter",
            "alert_to": "manager",
        }, content_type="application/json")
        assert r.status_code == 201
        data = r.get_json()
        assert "prompt_id" in data
        assert data["status"] == "active"

    def test_prompt_evaluate_endpoint(self, client):
        r = client.post("/api/efficiency/prompt/evaluate/restaurant", json={
            "prompt": "Are any chefs preparing fewer than 10 dishes per hour?"
        }, content_type="application/json")
        assert r.status_code == 200
        data = r.get_json()
        assert "findings"     in data
        assert "actions"      in data
        assert "alert_level"  in data

    def test_prompt_evaluate_missing_prompt_returns_400(self, client):
        r = client.post("/api/efficiency/prompt/evaluate/restaurant",
                        json={}, content_type="application/json")
        assert r.status_code == 400

    def test_invalid_vertical_returns_400(self, client):
        r = client.get("/api/efficiency/config/unknown")
        assert r.status_code == 400

    def test_dashboard_endpoint(self, client):
        r = client.get("/api/efficiency/dashboard?n_workers=5")
        assert r.status_code == 200
        data = r.get_json()
        assert "summary"      in data
        assert "per_vertical" in data
        assert data["summary"]["verticals"] == 5

    def test_worker_metrics_endpoint(self, client):
        r = client.get("/api/efficiency/worker/restaurant/W001?role=waiter")
        assert r.status_code == 200
        data = r.get_json()
        assert data["worker_id"] == "W001"
        assert "efficiency_score" in data

    def test_all_vertical_shift_reports(self, client):
        for v in ["retail", "restaurant", "industrial", "services", "farming"]:
            r = client.post(f"/api/efficiency/shift/{v}",
                            json={"n_workers": 5}, content_type="application/json")
            assert r.status_code == 200, f"{v} shift report failed"
