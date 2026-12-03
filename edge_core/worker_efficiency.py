"""
Worker Efficiency Intelligence Engine — CamTrack Phase 31.

Tracks per-worker metrics across all 5 verticals:
  • headcount (present / active / idle)
  • task throughput (dishes, units, scans, patrols …)
  • efficiency score (0–100)
  • real-time alerts when KPIs breach thresholds
  • prompt-based custom monitoring

Each vertical defines:
  - METRICS      : what we measure
  - THRESHOLDS   : when to alert
  - ALERT_RULES  : human-readable trigger descriptions
"""

from __future__ import annotations
import time
import uuid
import logging
import numpy as np
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

# ================================================================
# PER-VERTICAL METRIC DEFINITIONS
# ================================================================

VERTICAL_EFFICIENCY_CONFIG = {

    # ── RESTAURANT ───────────────────────────────────────────────
    "restaurant": {
        "worker_roles": ["waiter", "chef", "cashier", "kitchen_helper", "manager"],
        "metrics": {
            "dishes_served_per_hour":          {"unit": "dishes/hr",  "good": 15, "avg": 10, "poor": 5},
            "dishes_prepared_per_hour":        {"unit": "dishes/hr",  "good": 20, "avg": 13, "poor": 7},
            "table_wait_time_minutes":         {"unit": "minutes",    "good": 2,  "avg": 5,  "poor": 10, "lower_is_better": True},
            "order_error_rate_pct":            {"unit": "%",          "good": 1,  "avg": 3,  "poor": 7,  "lower_is_better": True},
            "table_unattended_minutes":        {"unit": "minutes",    "good": 1,  "avg": 3,  "poor": 7,  "lower_is_better": True},
            "kitchen_ticket_time_minutes":     {"unit": "minutes",    "good": 8,  "avg": 15, "poor": 25, "lower_is_better": True},
            "upsell_rate_pct":                 {"unit": "%",          "good": 25, "avg": 15, "poor": 5},
        },
        "alert_rules": [
            {"id": "R_WAIT_TABLE",    "condition": "table_unattended > 5 min",   "message": "⚠️ Table {zone} has been waiting {minutes} min — no waiter assigned",        "severity": "high"},
            {"id": "R_LOW_CHEF",      "condition": "dishes_prepared < 7/hr",      "message": "⚠️ Chef {worker} output low ({rate} dishes/hr). Check workstation.",          "severity": "medium"},
            {"id": "R_SLOW_SERVE",    "condition": "dishes_served < 5/hr",        "message": "⚠️ Waiter {worker} serving slowly ({rate} dishes/hr). Manager to check.",     "severity": "medium"},
            {"id": "R_TICKET_DELAY",  "condition": "ticket_time > 20 min",        "message": "🔴 Order {order_id} in kitchen {minutes} min — escalate to head chef.",       "severity": "critical"},
            {"id": "R_HIGH_ERROR",    "condition": "order_errors > 3%",           "message": "🔴 Order error rate {rate}% — quality briefing required.",                    "severity": "critical"},
        ],
        "efficiency_formula": "0.3*dishes_served_norm + 0.3*dishes_prepared_norm + 0.2*(1-wait_time_norm) + 0.2*(1-error_rate_norm)",
        "kpi_summary_keys": ["dishes_served_per_hour", "dishes_prepared_per_hour", "table_wait_time_minutes"],
    },

    # ── RETAIL ───────────────────────────────────────────────────
    "retail": {
        "worker_roles": ["cashier", "floor_staff", "supervisor", "security", "stockroom"],
        "metrics": {
            "items_scanned_per_minute":        {"unit": "items/min",  "good": 25, "avg": 15, "poor": 7},
            "customers_served_per_hour":       {"unit": "cust/hr",   "good": 30, "avg": 20, "poor": 10},
            "shelf_restocked_zones_per_hour":  {"unit": "zones/hr",  "good": 8,  "avg": 5,  "poor": 2},
            "customer_idle_at_counter_min":    {"unit": "minutes",   "good": 1,  "avg": 3,  "poor": 7,  "lower_is_better": True},
            "cashier_idle_minutes_per_hour":   {"unit": "min/hr",    "good": 5,  "avg": 15, "poor": 30, "lower_is_better": True},
            "queue_resolution_time_minutes":   {"unit": "minutes",   "good": 3,  "avg": 7,  "poor": 15, "lower_is_better": True},
            "upsell_success_rate_pct":         {"unit": "%",         "good": 20, "avg": 10, "poor": 3},
        },
        "alert_rules": [
            {"id": "R_CASHIER_IDLE",  "condition": "cashier_idle > 15 min/hr",   "message": "⚠️ Cashier {worker} idle {minutes} min — reassign to floor support.",          "severity": "medium"},
            {"id": "R_LONG_QUEUE",    "condition": "queue > 5 customers",          "message": "🔴 Counter {zone}: {count} customers waiting — open additional counter now.", "severity": "critical"},
            {"id": "R_SLOW_SCAN",     "condition": "scan_rate < 7 items/min",      "message": "⚠️ Cashier {worker} scan rate {rate}/min — training recommended.",            "severity": "medium"},
            {"id": "R_SHELF_EMPTY",   "condition": "shelf gap in zone X",          "message": "⚠️ Zone {zone} shelf empty — no restock in {minutes} min.",                   "severity": "high"},
            {"id": "R_CUST_WAIT",     "condition": "customer waiting > 5 min",     "message": "⚠️ Customer at counter {zone} waiting {minutes} min without attention.",       "severity": "high"},
        ],
        "efficiency_formula": "0.3*scan_rate_norm + 0.3*cust_served_norm + 0.2*(1-idle_norm) + 0.2*restock_norm",
        "kpi_summary_keys": ["items_scanned_per_minute", "customers_served_per_hour", "cashier_idle_minutes_per_hour"],
    },

    # ── INDUSTRIAL / FACTORY ─────────────────────────────────────
    "industrial": {
        "worker_roles": ["machine_operator", "quality_inspector", "forklift_driver", "assembler", "supervisor", "maintenance"],
        "metrics": {
            "units_produced_per_hour":         {"unit": "units/hr",  "good": 50, "avg": 35, "poor": 20},
            "defect_rate_pct":                 {"unit": "%",         "good": 1,  "avg": 3,  "poor": 8,  "lower_is_better": True},
            "machine_uptime_pct":              {"unit": "%",         "good": 95, "avg": 85, "poor": 70},
            "ppe_compliance_pct":              {"unit": "%",         "good": 100,"avg": 90, "poor": 80},
            "idle_time_pct":                   {"unit": "%",         "good": 5,  "avg": 15, "poor": 30, "lower_is_better": True},
            "break_violation_count":           {"unit": "count",     "good": 0,  "avg": 1,  "poor": 3,  "lower_is_better": True},
            "safety_incident_count":           {"unit": "count",     "good": 0,  "avg": 0,  "poor": 1,  "lower_is_better": True},
            "line_efficiency_pct":             {"unit": "%",         "good": 90, "avg": 75, "poor": 60},
        },
        "alert_rules": [
            {"id": "I_LOW_OUTPUT",    "condition": "output < 20 units/hr",         "message": "⚠️ Operator {worker} output {rate}/hr — below minimum. Supervisor to check.", "severity": "high"},
            {"id": "I_HIGH_DEFECT",   "condition": "defect_rate > 5%",             "message": "🔴 {worker} defect rate {rate}% — halt line, QC inspection required.",        "severity": "critical"},
            {"id": "I_NO_PPE",        "condition": "ppe_non_compliant",             "message": "🔴 Worker {worker} in zone {zone} without PPE — stop until compliant.",       "severity": "critical"},
            {"id": "I_IDLE_LINE",     "condition": "worker_idle > 20% of shift",   "message": "⚠️ Line {zone}: {count} workers idle {pct}% of time — rebalance tasks.",      "severity": "medium"},
            {"id": "I_MACHINE_DOWN",  "condition": "machine_uptime < 70%",         "message": "🔴 Machine {zone} uptime {pct}% — maintenance team required immediately.",    "severity": "critical"},
        ],
        "efficiency_formula": "0.3*output_norm + 0.2*(1-defect_norm) + 0.2*uptime_norm + 0.2*ppe_norm + 0.1*(1-idle_norm)",
        "kpi_summary_keys": ["units_produced_per_hour", "defect_rate_pct", "ppe_compliance_pct"],
    },

    # ── SERVICES / CAMPUS / HEALTHCARE ───────────────────────────
    "services": {
        "worker_roles": ["security_guard", "receptionist", "nurse", "janitor", "technician", "supervisor"],
        "metrics": {
            "patrol_zones_per_hour":           {"unit": "zones/hr",  "good": 10, "avg": 7,  "poor": 4},
            "visitor_processing_time_min":     {"unit": "minutes",   "good": 2,  "avg": 5,  "poor": 10, "lower_is_better": True},
            "incident_response_time_seconds":  {"unit": "seconds",   "good": 30, "avg": 90, "poor": 300,"lower_is_better": True},
            "patient_wait_time_minutes":       {"unit": "minutes",   "good": 5,  "avg": 15, "poor": 30, "lower_is_better": True},
            "zone_coverage_pct":               {"unit": "%",         "good": 100,"avg": 85, "poor": 70},
            "unattended_visitor_minutes":      {"unit": "minutes",   "good": 1,  "avg": 3,  "poor": 7,  "lower_is_better": True},
            "cleaning_completion_pct":         {"unit": "%",         "good": 100,"avg": 90, "poor": 75},
        },
        "alert_rules": [
            {"id": "S_UNATTENDED",    "condition": "visitor unattended > 5 min",   "message": "⚠️ Visitor at {zone} waiting {minutes} min — receptionist to attend.",         "severity": "high"},
            {"id": "S_PATROL_GAP",    "condition": "zone not patrolled > 30 min",  "message": "⚠️ Zone {zone} not patrolled in {minutes} min — guard to sweep now.",          "severity": "high"},
            {"id": "S_NURSE_SLOW",    "condition": "patient_wait > 15 min",        "message": "⚠️ Patient in {zone} waiting {minutes} min — nurse allocation needed.",         "severity": "high"},
            {"id": "S_LOW_COVERAGE",  "condition": "zone_coverage < 70%",          "message": "🔴 Sector {zone} coverage {pct}% — shift rebalancing required.",               "severity": "critical"},
            {"id": "S_SLOW_RESPONSE", "condition": "incident_response > 300 sec",  "message": "🔴 Incident at {zone} — response delayed {seconds}s. Escalate to supervisor.",  "severity": "critical"},
        ],
        "efficiency_formula": "0.25*patrol_norm + 0.25*(1-wait_norm) + 0.25*coverage_norm + 0.25*(1-response_norm)",
        "kpi_summary_keys": ["patrol_zones_per_hour", "visitor_processing_time_min", "zone_coverage_pct"],
    },

    # ── FARMING / AGRI ───────────────────────────────────────────
    "farming": {
        "worker_roles": ["harvester", "irrigator", "sprayer", "equipment_operator", "supervisor", "guard"],
        "metrics": {
            "area_harvested_per_hour_sqm":     {"unit": "m²/hr",     "good": 500,"avg": 320, "poor": 150},
            "irrigation_coverage_pct":         {"unit": "%",         "good": 100,"avg": 85,  "poor": 65},
            "spray_coverage_pct":              {"unit": "%",         "good": 100,"avg": 90,  "poor": 75},
            "equipment_utilisation_pct":       {"unit": "%",         "good": 90, "avg": 70,  "poor": 50},
            "worker_idle_pct":                 {"unit": "%",         "good": 5,  "avg": 15,  "poor": 30, "lower_is_better": True},
            "ppe_sprayer_compliance_pct":      {"unit": "%",         "good": 100,"avg": 90,  "poor": 70},
            "task_completion_rate_pct":        {"unit": "%",         "good": 95, "avg": 80,  "poor": 60},
        },
        "alert_rules": [
            {"id": "AG_IDLE_CREW",    "condition": "workers idle > 20%",           "message": "⚠️ {count} workers idle in {zone} — supervisor to reassign tasks.",            "severity": "medium"},
            {"id": "AG_LOW_HARVEST",  "condition": "harvest rate < 150 m²/hr",     "message": "⚠️ Harvest team at {zone}: {rate} m²/hr — below target. Check tools/health.", "severity": "high"},
            {"id": "AG_NO_PPE",       "condition": "sprayer without PPE",           "message": "🔴 Sprayer {worker} without mask/gloves — stop spray, PPE mandatory.",         "severity": "critical"},
            {"id": "AG_EQUIP_IDLE",   "condition": "equipment idle > 30 min",      "message": "⚠️ Equipment at {zone} idle {minutes} min — operator check required.",          "severity": "medium"},
            {"id": "AG_LOW_COVERAGE", "condition": "irrigation_coverage < 65%",    "message": "⚠️ Irrigation in {zone} only {pct}% — reroute crew or check blockage.",         "severity": "high"},
        ],
        "efficiency_formula": "0.3*harvest_norm + 0.2*irrigation_norm + 0.2*equipment_norm + 0.2*ppe_norm + 0.1*(1-idle_norm)",
        "kpi_summary_keys": ["area_harvested_per_hour_sqm", "irrigation_coverage_pct", "worker_idle_pct"],
    },
}

# ================================================================
# WORKER EFFICIENCY ENGINE
# ================================================================

class WorkerEfficiencyEngine:
    """
    Tracks worker efficiency for a given vertical.
    Generates synthetic real-time data for demo/tests;
    in production replace _generate_worker_snapshot() with
    actual camera/sensor data.
    """

    def __init__(self, vertical: str, seed: int = 42):
        vertical = vertical.lower()
        if vertical not in VERTICAL_EFFICIENCY_CONFIG:
            raise ValueError(f"Unknown vertical: {vertical}")
        self.vertical = vertical
        self.cfg = VERTICAL_EFFICIENCY_CONFIG[vertical]
        self.rng = np.random.default_rng(seed)

    # ── PUBLIC API ───────────────────────────────────────────────

    def get_headcount(self, total_workers: int = 10) -> dict:
        """Return current headcount breakdown."""
        active  = int(self.rng.integers(max(1, total_workers - 3), total_workers + 1))
        idle    = int(self.rng.integers(0, max(1, total_workers - active + 2)))
        absent  = total_workers - active
        on_break= int(self.rng.integers(0, max(1, idle + 1)))
        return {
            "total_registered": total_workers,
            "present":  active,
            "active":   max(0, active - on_break),
            "on_break": on_break,
            "idle":     max(0, idle - on_break),
            "absent":   max(0, absent),
            "coverage_pct": round(active / total_workers * 100, 1),
        }

    def get_worker_metrics(self, worker_id: str, role: str = None) -> dict:
        """Return per-worker KPI snapshot."""
        if role is None:
            role = self.rng.choice(self.cfg["worker_roles"])
        metrics = {}
        for key, cfg in self.cfg["metrics"].items():
            good, poor = cfg["good"], cfg["poor"]
            lo, hi = (poor, good) if good > poor else (good, poor)
            val = float(self.rng.uniform(lo * 0.9, hi * 1.1))
            val = round(max(0, val), 2)
            metrics[key] = val
        score = self._compute_efficiency(metrics)
        alerts = self._check_alerts(worker_id, role, metrics)
        return {
            "worker_id": worker_id,
            "role": role,
            "metrics": metrics,
            "efficiency_score": score,
            "grade": self._grade(score),
            "alerts": alerts,
            "sampled_at": datetime.utcnow().isoformat(),
        }

    def get_shift_report(self, n_workers: int = 10, shift: str = "morning") -> dict:
        """Full shift report: headcount + all worker metrics + team efficiency."""
        headcount = self.get_headcount(n_workers)
        roles = self.cfg["worker_roles"]
        workers = []
        all_alerts = []
        for i in range(headcount["present"]):
            wid  = f"W{i+1:03d}"
            role = roles[i % len(roles)]
            w    = self.get_worker_metrics(wid, role)
            workers.append(w)
            all_alerts.extend(w["alerts"])

        scores = [w["efficiency_score"] for w in workers]
        team_efficiency = round(float(np.mean(scores)), 1) if scores else 0
        top_performer   = max(workers, key=lambda w: w["efficiency_score"]) if workers else None
        low_performer   = min(workers, key=lambda w: w["efficiency_score"]) if workers else None
        critical_alerts = [a for a in all_alerts if a["severity"] == "critical"]
        high_alerts     = [a for a in all_alerts if a["severity"] == "high"]

        return {
            "vertical": self.vertical,
            "shift": shift,
            "generated_at": datetime.utcnow().isoformat(),
            "headcount": headcount,
            "team_efficiency_score": team_efficiency,
            "team_grade": self._grade(team_efficiency),
            "workers": workers,
            "top_performer": top_performer,
            "low_performer": low_performer,
            "total_alerts": len(all_alerts),
            "critical_alerts": critical_alerts,
            "high_alerts": high_alerts,
            "all_alerts": all_alerts,
            "recommendations": self._recommendations(team_efficiency, all_alerts, workers),
            "kpi_summary": self._kpi_summary(workers),
        }

    def evaluate_custom_prompt(self, prompt: str, context: dict = None) -> dict:
        """
        Evaluate a manager's custom monitoring prompt against current state.
        In production, this calls Gemini VLM with live frame + prompt.
        In demo mode, returns structured mock response.
        """
        prompt_lower = prompt.lower()
        findings = []
        actions  = []

        # ── Restaurant heuristics ──────────────────────────────
        if "table" in prompt_lower and ("wait" in prompt_lower or "unattended" in prompt_lower):
            tables_waiting = int(self.rng.integers(0, 5))
            if tables_waiting > 0:
                findings.append(f"🪑 {tables_waiting} table(s) have been waiting >5 min without waiter attention")
                actions.append(f"Assign waiter immediately to table(s): {', '.join([str(i+1) for i in range(tables_waiting)])}")

        if "chef" in prompt_lower and ("slow" in prompt_lower or "efficiency" in prompt_lower or "dish" in prompt_lower):
            slow_chefs = int(self.rng.integers(0, 3))
            rate = round(float(self.rng.uniform(5, 10)), 1)
            if slow_chefs > 0:
                findings.append(f"👨‍🍳 {slow_chefs} chef(s) below target output ({rate} dishes/hr vs target 15/hr)")
                actions.append("Chef briefing: check ingredient prep and mise-en-place station")

        # ── Retail heuristics ──────────────────────────────────
        if "cashier" in prompt_lower and "idle" in prompt_lower:
            idle_cashiers = int(self.rng.integers(0, 4))
            if idle_cashiers > 0:
                findings.append(f"💤 {idle_cashiers} cashier(s) idle during peak hour")
                actions.append("Redirect idle cashiers to floor support or open additional counter")

        if "queue" in prompt_lower or "customer waiting" in prompt_lower:
            queue_depth = int(self.rng.integers(0, 8))
            if queue_depth > 3:
                findings.append(f"🚶 Queue depth: {queue_depth} customers waiting at checkout")
                actions.append(f"Open {max(1, queue_depth//4)} additional counter(s) immediately")

        # ── Industrial heuristics ──────────────────────────────
        if "ppe" in prompt_lower or "hardhat" in prompt_lower or "safety" in prompt_lower:
            violators = int(self.rng.integers(0, 3))
            if violators > 0:
                findings.append(f"⛑ {violators} worker(s) detected without PPE on shop floor")
                actions.append("Halt zone entry for non-compliant workers; safety officer to intervene")

        if "output" in prompt_lower or "production" in prompt_lower or "units" in prompt_lower:
            line_efficiency = round(float(self.rng.uniform(60, 95)), 1)
            if line_efficiency < 75:
                findings.append(f"⚙️ Production line efficiency: {line_efficiency}% (target 90%)")
                actions.append("Review bottleneck stations; consider overtime for catching up")

        # ── Farming heuristics ─────────────────────────────────
        if "harvest" in prompt_lower or "worker" in prompt_lower:
            idle_workers = int(self.rng.integers(0, 5))
            if idle_workers > 2:
                findings.append(f"🌾 {idle_workers} farm workers idle in field — below harvest target")
                actions.append("Supervisor to redistribute idle workers to under-covered harvest zones")

        # ── Generic ────────────────────────────────────────────
        if "efficiency" in prompt_lower or "performance" in prompt_lower:
            score = round(float(self.rng.uniform(55, 90)), 1)
            findings.append(f"📊 Current team efficiency: {score}/100 ({self._grade(score)} grade)")
            if score < 70:
                actions.append("Schedule performance review; identify training needs")

        if not findings:
            findings = ["✅ No issues detected matching your prompt at this time"]
            actions  = ["Continue monitoring — system will alert on threshold breach"]

        return {
            "prompt": prompt,
            "vertical": self.vertical,
            "findings": findings,
            "actions": actions,
            "alert_level": "critical" if any("🔴" in f for f in findings) else
                           "high"     if any("⚠️" in f for f in findings) else "ok",
            "evaluated_at": datetime.utcnow().isoformat(),
            "confidence": round(float(self.rng.uniform(0.78, 0.97)), 2),
        }

    # ── INTERNAL ─────────────────────────────────────────────────

    def _compute_efficiency(self, metrics: dict) -> float:
        """Normalise each metric to 0–100 and compute weighted average."""
        scores = []
        for key, val in metrics.items():
            cfg  = self.cfg["metrics"].get(key, {})
            good = cfg.get("good", 100)
            poor = cfg.get("poor", 0)
            lib  = cfg.get("lower_is_better", False)
            if good == poor:
                scores.append(50.0)
                continue
            if lib:
                norm = (poor - val) / (poor - good) * 100
            else:
                norm = (val  - poor) / (good - poor) * 100
            scores.append(max(0.0, min(100.0, norm)))
        return round(float(np.mean(scores)) if scores else 50.0, 1)

    def _grade(self, score: float) -> str:
        if score >= 90: return "A+ (Excellent)"
        if score >= 80: return "A  (Good)"
        if score >= 70: return "B  (Average)"
        if score >= 60: return "C  (Below Average)"
        return "D  (Needs Improvement)"

    def _check_alerts(self, worker_id: str, role: str, metrics: dict) -> list[dict]:
        alerts = []
        cfg = self.cfg["metrics"]

        for key, val in metrics.items():
            m   = cfg.get(key, {})
            lib = m.get("lower_is_better", False)
            poor= m.get("poor")
            if poor is None:
                continue
            triggered = (val > poor * 1.1) if lib else (val < poor * 0.9)
            if triggered:
                alerts.append({
                    "worker_id": worker_id,
                    "role": role,
                    "metric": key,
                    "value": val,
                    "threshold": poor,
                    "severity": "critical" if abs(val - poor) > abs(poor) * 0.5 else "high",
                    "message": f"{worker_id} ({role}): {key.replace('_',' ')} = {val} (threshold: {poor})",
                    "timestamp": datetime.utcnow().isoformat(),
                })
        return alerts

    def _recommendations(self, score: float, alerts: list, workers: list) -> list[str]:
        recs = []
        if score < 60:
            recs.append("🔴 Team efficiency critically low — immediate supervisor intervention required")
        elif score < 75:
            recs.append("⚠️ Team efficiency below target — schedule performance review this week")
        else:
            recs.append("✅ Team performing well — maintain current practices")

        critical = [a for a in alerts if a["severity"] == "critical"]
        if critical:
            recs.append(f"🔴 {len(critical)} critical alert(s) need immediate attention")

        roles = [w["role"] for w in workers]
        from collections import Counter
        role_counts = Counter(roles)
        bottleneck_role = role_counts.most_common()[-1][0] if role_counts else None
        if bottleneck_role:
            recs.append(f"📌 Consider adding more {bottleneck_role} staff to balance workload")

        return recs

    def _kpi_summary(self, workers: list) -> dict:
        summary = {}
        keys = self.cfg["kpi_summary_keys"]
        for key in keys:
            vals = [w["metrics"].get(key, 0) for w in workers if key in w["metrics"]]
            if vals:
                summary[key] = {
                    "avg":  round(float(np.mean(vals)),  2),
                    "min":  round(float(np.min(vals)),   2),
                    "max":  round(float(np.max(vals)),   2),
                    "unit": self.cfg["metrics"][key]["unit"],
                    "good": self.cfg["metrics"][key]["good"],
                    "poor": self.cfg["metrics"][key]["poor"],
                }
        return summary


# ================================================================
# PROMPT-BASED REAL-TIME MONITOR
# ================================================================

class PromptMonitor:
    """
    Manager defines what to watch via a plain-language prompt.
    System evaluates continuously and alerts only on matches.
    """

    _active_prompts: dict[str, dict] = {}  # prompt_id -> config

    @classmethod
    def add_prompt(cls, vertical: str, prompt: str, alert_to: str = "manager",
                   check_interval_seconds: int = 60) -> str:
        pid = str(uuid.uuid4())[:8]
        cls._active_prompts[pid] = {
            "id":          pid,
            "vertical":    vertical,
            "prompt":      prompt,
            "alert_to":    alert_to,
            "interval_s":  check_interval_seconds,
            "created_at":  datetime.utcnow().isoformat(),
            "last_checked": None,
            "trigger_count": 0,
            "active":      True,
        }
        logger.info(f"[PromptMonitor] Added prompt {pid}: {prompt[:60]}…")
        return pid

    @classmethod
    def evaluate_all(cls, vertical: str) -> list[dict]:
        engine = WorkerEfficiencyEngine(vertical)
        results = []
        for pid, cfg in cls._active_prompts.items():
            if not cfg["active"] or cfg["vertical"] != vertical:
                continue
            result = engine.evaluate_custom_prompt(cfg["prompt"])
            cfg["last_checked"]  = datetime.utcnow().isoformat()
            cfg["trigger_count"] += (1 if result["alert_level"] != "ok" else 0)
            results.append({"prompt_id": pid, **cfg, "result": result})
        return results

    @classmethod
    def list_prompts(cls, vertical: str = None) -> list[dict]:
        plist = list(cls._active_prompts.values())
        if vertical:
            plist = [p for p in plist if p["vertical"] == vertical]
        return plist

    @classmethod
    def remove_prompt(cls, prompt_id: str) -> bool:
        if prompt_id in cls._active_prompts:
            del cls._active_prompts[prompt_id]
            return True
        return False


# ================================================================
# CONVENIENCE FUNCTIONS
# ================================================================

def get_full_shift_report(vertical: str, n_workers: int = 10, shift: str = "morning") -> dict:
    return WorkerEfficiencyEngine(vertical).get_shift_report(n_workers, shift)


def get_all_verticals_efficiency(n_workers: int = 10) -> dict:
    result = {}
    for v in VERTICAL_EFFICIENCY_CONFIG:
        engine = WorkerEfficiencyEngine(v, seed=hash(v) % (2**31))
        report = engine.get_shift_report(n_workers)
        result[v] = {
            "team_efficiency_score": report["team_efficiency_score"],
            "team_grade":            report["team_grade"],
            "headcount":             report["headcount"],
            "critical_alerts":       len(report["critical_alerts"]),
            "total_alerts":          report["total_alerts"],
            "kpi_summary":           report["kpi_summary"],
            "recommendations":       report["recommendations"],
        }
    return result


def analyze_live_workforce_frame(
    vertical: str,
    frame: np.ndarray,
    owner_prompt: str = "",
    conf_threshold: float = 0.4,
    detections_override: list[dict] | None = None,
) -> dict:
    """Run live ONNX + ByteTrack + PTA analysis on a real video frame to compute labor count & efficiency."""
    from edge_core.bytetrack import ByteTracker
    from edge_core.pta_analyzer import analyze_people_things_actions
    from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine

    v = vertical.lower()
    if v not in VERTICAL_EFFICIENCY_CONFIG:
        raise ValueError(f"Unknown vertical: {vertical}")

    if detections_override is not None:
        raw_dets = detections_override
        model_status = "override"
        alerts = []
        for d in raw_dets:
            lbl = str(d.get("class_name") or d.get("label") or "").lower()
            if any(k in lbl for k in ("missing", "off", "conceal", "idle", "fire", "fall", "wild_animal", "tailgat")):
                alerts.append({**d, "class_name": lbl, "is_alert": True, "is_critical": True})
    else:
        infer_res = VerticalInferenceEngine(v).analyze_frame(frame, conf_thresh=conf_threshold)
        raw_dets = infer_res.get("detections", [])
        alerts = infer_res.get("alerts", [])
        model_status = infer_res.get("model_status", "unknown")

    tracker = ByteTracker()
    tracked = tracker.update([
        {
            "bbox": d.get("bbox", [0.1, 0.1, 0.3, 0.5]),
            "confidence": float(d.get("confidence", 0.7)),
            "class_name": d.get("class_name", d.get("label", "person")),
        }
        for d in raw_dets if d.get("bbox")
    ])

    pta = analyze_people_things_actions(
        frame=frame,
        detections=raw_dets,
        actions_observed=[a.get("class_name", "alert") for a in alerts] or None,
    )

    labor_detected = max(pta["people_count"], sum(1 for d in raw_dets if "worker" in str(d.get("class_name", "")).lower()))
    penalty = len(alerts) * 12.0 + (15.0 if pta.get("floor_anomaly_detected") else 0.0)
    live_efficiency = round(max(10.0, min(100.0, 92.0 - penalty)), 1)

    engine = WorkerEfficiencyEngine(v)
    prompt_eval = engine.evaluate_custom_prompt(owner_prompt) if owner_prompt.strip() else None

    return {
        "vertical": v,
        "model_status": model_status,
        "labor_detected": labor_detected,
        "tracked_count": len(tracked),
        "live_efficiency_score": live_efficiency,
        "live_grade": engine._grade(live_efficiency),
        "detections": raw_dets,
        "alerts": alerts,
        "pta": pta,
        "prompt_evaluation": prompt_eval,
        "analyzed_at": datetime.utcnow().isoformat(),
    }
