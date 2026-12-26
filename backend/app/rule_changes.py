"""Phase 7: history of alert-rule changes, and undo.

Every create, update and delete (from the Rules page or a confirmed assistant draft) is stored with the rule as it
was before and after. Undo applies the reverse change and records it too, so an undo can itself be undone. Only a
rule's latest change can be undone, so changes are never reversed out of order.
"""

from __future__ import annotations

from typing import Any, Optional

from backend.app import alerts as alert_engine
from backend.app.extensions import db
from backend.app.models import AlertRule, AuditLog, RuleChange

SNAPSHOT_KEYS = ("name", "enabled", "event_types", "camera_ids", "zone_ids", "min_severity", "schedule", "min_count",
                 "window_minutes", "field", "field_min", "cooldown_seconds", "channel_ids", "send_in_quiet_hours",
                 "is_default")


def snapshot(rule: AlertRule) -> dict[str, Any]:
    d = rule.to_dict()
    return {k: d[k] for k in SNAPSHOT_KEYS}


def record(org_id: int, user_id: Optional[int], action: str, rule: AlertRule, before: Optional[dict[str, Any]],
           source: str = "rules_page", request_text: Optional[str] = None) -> RuleChange:
    """Store one change. Call after the rule is flushed (so it has an id) and before commit."""
    after = None if action == "delete" else snapshot(rule)
    change = RuleChange(organization_id=org_id, user_id=user_id, rule_id=rule.id, rule_name=rule.name[:120],
                        action=action, source=source, before_json=before, after_json=after,
                        request_text=(request_text or None) and request_text[:500])
    db.session.add(change)
    db.session.flush()
    return change


def _apply(rule: AlertRule, snap: dict[str, Any], org_id: int) -> Optional[str]:
    fields, err = alert_engine.validate_rule(snap, org_id)
    if err:
        return err
    for key, value in fields.items():
        setattr(rule, key, value)
    rule.is_default = bool(snap.get("is_default"))
    return None


def undo(org_id: int, user_id: Optional[int], change_id: int) -> tuple[Optional[RuleChange], Optional[str]]:
    """Reverse one change. Returns (the new change that reversed it, None) or (None, a plain error)."""
    change = RuleChange.query.filter_by(id=change_id, organization_id=org_id).first()
    if change is None:
        return None, "That change was not found."
    if change.undone_by:
        return None, "That change has already been undone."
    later = (RuleChange.query.filter(RuleChange.organization_id == org_id, RuleChange.rule_id == change.rule_id,
                                     RuleChange.id > change.id, RuleChange.undone_by.is_(None))
             .order_by(RuleChange.id.desc()).first())
    if later is not None and later.source != "undo":
        return None, f"“{change.rule_name}” was changed again later. Undo the later change first."

    rule = AlertRule.query.filter_by(id=change.rule_id, organization_id=org_id).first() if change.rule_id else None
    if change.action == "create":
        if rule is None:
            return None, "That rule no longer exists."
        before = snapshot(rule)
        reverse = record(org_id, user_id, "delete", rule, before, source="undo")
        db.session.delete(rule)
    elif change.action == "update":
        if rule is None:
            return None, "That rule was deleted later, so this change cannot be undone."
        before = snapshot(rule)
        err = _apply(rule, change.before_json or {}, org_id)
        if err:
            return None, f"Could not restore the rule: {err}"
        db.session.flush()
        reverse = record(org_id, user_id, "update", rule, before, source="undo")
    elif change.action == "delete":
        snap = change.before_json or {}
        rule = AlertRule(organization_id=org_id, name=snap.get("name") or change.rule_name, event_types=["*"])
        err = _apply(rule, snap, org_id)
        if err:
            return None, f"Could not bring the rule back: {err}"
        db.session.add(rule)
        db.session.flush()
        reverse = record(org_id, user_id, "create", rule, None, source="undo")
    else:
        return None, "Unknown change."
    change.undone_by = reverse.id
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action="UNDO_ALERT_RULE_CHANGE",
                            detail=f"Undid change #{change.id} ({change.action} '{change.rule_name}')"[:255]))
    return reverse, None
