"""Phase 13: combine pilot shops' reports and decide each feature's status from the build-plan gates.

Each pilot shop downloads its own report (``/api/pilot/report``): counts and measured figures only, with a shop code
instead of its name. This module checks those reports and applies the gates:

- REAL: precision >= 85% over at least 50 rated alerts, no camera above 5 false alerts per day, a passing
  end-to-end test (``edge_core.accuracy.gate_status``). BETA: precision >= 70%. Otherwise EXPERIMENTAL.
- Pilot rules on top (MASTER_PLAN row 13): at least 3 shops, each with a pilot of at least 14 days in which at least
  90% of that feature's alerts were rated. Shops that miss this are listed but not counted.
- Precision is pooled over the counted shops. False alerts are checked camera by camera, on cameras that produced
  at least one alert for the feature and were online for at least 24 hours; the worst camera decides.
- Heuristic features (fire/smoke, fall) never go above EXPERIMENTAL. A feature below its gate is demoted, not hidden.
- Features that raise no alerts (sign-in, reports, billing...) have no precision to gate on; their pilot use is
  shown and the owner decides.

Nothing here edits features.yaml; it proposes, and a person applies the change.
"""

from __future__ import annotations

import hashlib
import json
from statistics import median
from typing import Any, Callable, Iterable, Optional

from edge_core.accuracy import (
    BETA_MIN_PRECISION,
    MIN_CONFIRMED,
    REAL_MIN_LIVE_HOURS,
    gate_status,
    wilson_interval,
)

REPORT_SCHEMA = "camtrack-pilot-report/1"
PILOT_MIN_SHOPS = 3
PILOT_MIN_DAYS = 14
PILOT_MIN_RATED_SHARE = 0.90
HEURISTIC_FEATURES = frozenset({"fire_smoke_heuristic", "fall_hint_assistive"})
GATED_STATUSES = ("EXPERIMENTAL", "BETA", "REAL")
RANK = {s: i for i, s in enumerate(GATED_STATUSES)}


# -- report integrity --------------------------------------------------------------------------------------------
def _plain_numbers(x: Any) -> Any:
    """Whole-number floats as ints, so the checksum is the same after a browser saves the file: JavaScript writes
    1.0 as 1. Other floats already print the same in both (shortest round-trip form)."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, dict):
        return {k: _plain_numbers(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain_numbers(v) for v in x]
    return x


def canonical(obj: dict[str, Any]) -> bytes:
    return json.dumps(_plain_numbers(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def checksum(report: dict[str, Any]) -> str:
    """SHA-256 of the report without its checksum field. It shows a file was changed by accident; it is not a
    signature and does not stop someone from editing a report on purpose."""
    body = {k: v for k, v in report.items() if k != "checksum"}
    return hashlib.sha256(canonical(body)).hexdigest()


def validate_report(report: Any) -> list[str]:
    """Problems that make a report unusable (empty list: usable)."""
    if not isinstance(report, dict):
        return ["not a JSON object"]
    problems = []
    if report.get("schema") != REPORT_SCHEMA:
        problems.append(f"schema is {report.get('schema')!r}, expected {REPORT_SCHEMA!r}")
    if not isinstance(report.get("shop_code"), str) or not report.get("shop_code"):
        problems.append("shop_code missing")
    pilot = report.get("pilot")
    if not isinstance(pilot, dict) or not isinstance(pilot.get("window_days"), (int, float)):
        problems.append("pilot.window_days missing")
    if not isinstance(report.get("features"), dict):
        problems.append("features missing")
    if report.get("checksum") != checksum(report):
        problems.append("checksum does not match: the file was changed after it was downloaded")
    return problems


# -- per-feature decision ----------------------------------------------------------------------------------------
def _num(x: Any) -> float:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def _shop_feature(report: dict[str, Any], feature_id: str) -> Optional[dict[str, Any]]:
    data = (report.get("features") or {}).get(feature_id)
    return data if isinstance(data, dict) and data.get("alerts") else None


def decide_alert_feature(feature: dict[str, Any], reports: list[dict[str, Any]], e2e_passed: bool) -> dict[str, Any]:
    fid, current = feature["id"], str(feature.get("status", "EXPERIMENTAL")).upper()
    shops, counted, notes, warnings = [], [], [], []
    for r in reports:
        data = _shop_feature(r, fid)
        if data is None:
            continue
        days = _num((r.get("pilot") or {}).get("window_days"))
        alerts = int(_num(data.get("alerts")))
        up, down = int(_num(data.get("rated_correct"))), int(_num(data.get("rated_wrong")))
        rated_share = (up + down) / alerts if alerts else 0.0
        why_not = []
        if days < PILOT_MIN_DAYS:
            why_not.append(f"pilot {days:g} days (needs {PILOT_MIN_DAYS})")
        if rated_share < PILOT_MIN_RATED_SHARE:
            why_not.append(f"{rated_share:.0%} of alerts rated (needs {PILOT_MIN_RATED_SHARE:.0%})")
        row = {"shop_code": r["shop_code"], "days": days, "alerts": alerts, "rated_correct": up, "rated_wrong": down,
               "unrated": alerts - up - down, "rated_share": round(rated_share, 4),
               "precision": round(up / (up + down), 4) if up + down else None,
               "counted": not why_not, "not_counted_because": why_not or None}
        shops.append(row)
        if why_not:
            notes.append(f"{r['shop_code']} not counted: {'; '.join(why_not)}")
            continue
        counted.append((r, data, row))
        if row["precision"] is not None and up + down >= 10 and row["precision"] < BETA_MIN_PRECISION:
            warnings.append(f"{r['shop_code']}: precision {row['precision']:.1%} on {up + down} rated alerts")

    up = sum(row["rated_correct"] for _, _, row in counted)
    down = sum(row["rated_wrong"] for _, _, row in counted)
    rated = up + down
    precision = round(up / rated, 4) if rated else None
    all_alerts = sum(s["alerts"] for s in shops)
    all_up = sum(s["rated_correct"] for s in shops)

    worst_fa, worst_cam, short_cams, cams_over = None, None, 0, 0
    live_hours = None
    for r, data, _row in counted:
        shop_hours = 0.0
        for cam in data.get("cameras") or []:
            if not _num(cam.get("alerts")):
                continue
            hours = _num(cam.get("online_hours"))
            shop_hours += hours
            if hours < REAL_MIN_LIVE_HOURS:
                short_cams += 1
                continue
            fa = cam.get("false_alerts_per_day")
            if not isinstance(fa, (int, float)):
                continue
            if fa > 5.0:
                cams_over += 1
            if worst_fa is None or fa > worst_fa:
                worst_fa, worst_cam = float(fa), f"{r['shop_code']} {cam.get('camera')}"
        live_hours = shop_hours if live_hours is None else min(live_hours, shop_hours)
    if short_cams:
        notes.append(f"{short_cams} camera(s) online under {REAL_MIN_LIVE_HOURS:.0f} h left out of false-alert figures")

    gate = gate_status(precision=precision, confirmed=rated, min_confirmed=MIN_CONFIRMED["events"],
                       false_alerts_per_day=worst_fa, live_hours=live_hours or 0.0, e2e_passed=e2e_passed)
    reasons = list(gate["reasons"])
    if len(counted) < PILOT_MIN_SHOPS:
        decision, proposed = "NOT_ENOUGH_DATA", current
        reasons.insert(0, f"{len(counted)} shop(s) counted (needs {PILOT_MIN_SHOPS})")
    else:
        proposed = gate["status"]
        if fid in HEURISTIC_FEATURES and proposed != "EXPERIMENTAL":
            reasons.append("heuristic feature: stays EXPERIMENTAL until a measured model replaces it")
            proposed = "EXPERIMENTAL"
        if current not in RANK:
            decision, proposed = "KEEP", current
        elif RANK[proposed] > RANK[current]:
            decision = "PROMOTE"
        elif RANK[proposed] < RANK[current]:
            decision = "DEMOTE"
        else:
            decision = "KEEP"
        if gate["status"] == "EXPERIMENTAL" and "not enough confirmed labels" in " ".join(gate["reasons"]):
            decision, proposed = "NOT_ENOUGH_DATA", current
    ci = wilson_interval(up, rated)
    return {
        "feature_id": fid, "name": feature.get("name"), "kind": "alerts", "current_status": current,
        "proposed_status": proposed, "decision": decision, "reasons": reasons, "notes": notes,
        "warnings": warnings, "shops_with_data": len(shops), "shops_counted": len(counted),
        "rated_alerts": rated, "rated_correct": up, "rated_wrong": down, "precision": precision,
        "precision_95ci": list(ci) if ci else None,
        "precision_if_unrated_wrong": round(all_up / all_alerts, 4) if all_alerts else None,
        "worst_camera_false_alerts_per_day": worst_fa, "worst_camera": worst_cam,
        "cameras_over_5_false_alerts": cams_over, "e2e_passed": e2e_passed, "shops": shops,
    }


def decide_usage_feature(feature: dict[str, Any], reports: list[dict[str, Any]]) -> dict[str, Any]:
    fid = feature["id"]
    used = []
    for r in reports:
        days = int(_num(((r.get("usage") or {}).get("feature_days") or {}).get(fid)))
        if days:
            used.append({"shop_code": r["shop_code"], "days_used": days,
                         "window_days": _num((r.get("pilot") or {}).get("window_days"))})
    return {"feature_id": fid, "name": feature.get("name"), "kind": "usage",
            "current_status": str(feature.get("status", "EXPERIMENTAL")).upper(),
            "proposed_status": str(feature.get("status", "EXPERIMENTAL")).upper(), "decision": "OWNER_DECIDES",
            "reasons": ["raises no alerts, so there is no precision to gate on; promotion needs a gate set by the owner"],
            "shops_using": len(used), "usage": used}


def decide(features: Iterable[dict[str, Any]], reports: list[dict[str, Any]], alert_features: set[str],
           e2e_passed: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
    out = []
    for feat in features:
        status = str(feat.get("status", "")).upper()
        if status not in RANK:
            continue  # DISABLED / NOT_FEASIBLE are not up for promotion
        if feat["id"] in alert_features:
            out.append(decide_alert_feature(feat, reports, e2e_passed(feat)))
        else:
            out.append(decide_usage_feature(feat, reports))
    return out


# -- owner feedback across shops ---------------------------------------------------------------------------------
def feedback_summary(reports: list[dict[str, Any]]) -> dict[str, Any]:
    checkins = [c for r in reports for c in (r.get("checkins") or [])]
    useful = [int(c["usefulness"]) for c in checkins if isinstance(c.get("usefulness"), int)]
    prices = [int(c["monthly_price_inr"]) for c in checkins if isinstance(c.get("monthly_price_inr"), int)]
    pay = {k: sum(1 for c in checkins if c.get("would_pay") == k) for k in ("yes", "maybe", "no")}
    # the latest answer per shop says where each shop ended up
    latest = {}
    for r in reports:
        cs = sorted(r.get("checkins") or [], key=lambda c: c.get("created_at") or "")
        if cs:
            latest[r["shop_code"]] = cs[-1].get("would_pay")
    return {"checkins": len(checkins), "usefulness_mean": round(sum(useful) / len(useful), 2) if useful else None,
            "usefulness_counts": {str(i): useful.count(i) for i in range(1, 6)}, "would_pay": pay,
            "latest_would_pay_by_shop": latest, "prices_typed": len(prices),
            "price_median_inr": median(prices) if prices else None,
            "price_range_inr": [min(prices), max(prices)] if prices else None}
