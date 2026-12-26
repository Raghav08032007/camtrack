"""Phase 7: each rule's metric against its own baseline.

A rule's metric is the number of stored events it matches (kind, camera, zone, severity, measured value and
schedule; the "N within M minutes" count is not applied), per day, in the shop's time zone. The recent window is
the last `days` full local days up to now; the baseline is the `base_days` days before it. A baseline is reported
only when the shop has records for at least MIN_BASELINE_DAYS of those days; otherwise it says so.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from backend.app import alerts as alert_engine
from backend.app.extensions import db
from backend.app.models import AlertRule, Event, Organization

MIN_BASELINE_DAYS = 7
MAX_EVENTS = 50000


def _first_record(org: Organization) -> datetime:
    first = db.session.query(db.func.min(Event.occurred_at)).filter(Event.organization_id == org.id).scalar()
    return min(x for x in (first, org.created_at) if x is not None) if (first or org.created_at) else datetime.utcnow()


def baselines(org_id: int, days: int = 7, base_days: int = 28, now: Optional[datetime] = None
              ) -> list[dict[str, Any]]:
    org = db.session.get(Organization, org_id)
    if org is None:
        return []
    now = now or alert_engine.utcnow()
    zone = alert_engine.org_zone(org)
    recent_start = now - timedelta(days=days)
    base_start = recent_start - timedelta(days=base_days)
    events = (Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= base_start,
                                 Event.occurred_at < now).order_by(Event.occurred_at).limit(MAX_EVENTS).all())
    first = _first_record(org)
    covered = max(0.0, (recent_start - max(base_start, first)).total_seconds() / 86400)
    out = []
    for rule in AlertRule.query.filter_by(organization_id=org_id).order_by(AlertRule.id).all():
        recent = base = 0
        sched = rule.schedule_json or {}
        for e in events:
            if not alert_engine.matches(rule, e):
                continue
            if sched and not alert_engine.schedule_allows(sched, alert_engine.to_local(e.occurred_at, zone)):
                continue
            if e.occurred_at >= recent_start:
                recent += 1
            else:
                base += 1
        per_day = round(recent / days, 2)
        row: dict[str, Any] = {"rule_id": rule.id, "rule": rule.name, "days": days, "events": recent,
                               "per_day": per_day, "baseline_days": round(covered, 1), "baseline_per_day": None,
                               "enough_history": covered >= MIN_BASELINE_DAYS, "trend": None,
                               "truncated": len(events) >= MAX_EVENTS}
        if row["enough_history"]:
            b = round(base / covered, 2)
            row["baseline_per_day"] = b
            if b == 0:
                row["trend"] = "new" if recent else "same"
            else:
                ratio = per_day / b
                row["trend"] = "higher" if ratio >= 1.5 else "lower" if ratio <= 0.67 else "same"
        out.append(row)
    return out


def trend_text(row: dict[str, Any]) -> str:
    if not row["enough_history"]:
        return f"{row['per_day']} a day (not enough history yet for a usual level: {row['baseline_days']} days)"
    words = {"higher": "well above", "lower": "well below", "same": "about the same as", "new": "new; usually none"}
    if row["trend"] == "new":
        return f"{row['per_day']} a day (usually none)"
    return f"{row['per_day']} a day, {words[row['trend']]} usual ({row['baseline_per_day']} a day)"
