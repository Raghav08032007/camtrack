"""Phase 11: several branches (sites) in one shop account.

Branch access: the owner can limit a manager or installer login to some branches (``User.site_ids``). The limit is
read from the database on every request, so a change applies at once, not when the login token expires.

Fail-closed: a branch-limited login can reach only the endpoints in ``BRANCH_SCOPED``, each of which filters by the
login's branches. Every other API endpoint answers 403 for it, so a new page cannot leak another branch's data by
forgetting a filter; it stays closed until it is scoped and added here.

Roll-up: ``summary()`` counts, per branch, cameras and their status, events by severity, alerts sent and alerts not
yet looked at, for a time window; the totals row is computed separately from the event log so a test can prove the
branches add up.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required, verify_jwt_in_request
from sqlalchemy import func

from backend.app.validation import int_arg
from backend.app.extensions import db
from backend.app.models import AlertDelivery, AuditLog, Camera, Event, Organization, Site, User

branches_bp = Blueprint("branches", __name__, url_prefix="/api/branches")

# Endpoints a branch-limited login may use; each one filters by branch (see the tests that sweep the URL map).
BRANCH_SCOPED = {
    "auth.me", "auth.refresh", "auth.login", "account.options", "account.forgot_password", "account.reset_password",
    "account.confirm_email", "account.send_confirm_email",
    "branches.branch_summary",
    "api.list_sites", "api.list_cameras", "api.get_camera", "api.get_camera_stream_url",
    "api.list_events", "api.get_event", "api.update_event_feedback", "api.search_events_metadata",
    "api.serve_storage", "api.api_health",
    "live_view.live_start", "live_view.live_frame",
    "smart_search.search", "smart_search.search_feedback", "smart_search.search_pictures", "smart_search.picture_status",
    "mfa.setup", "mfa.enable", "mfa.disable", "mfa.verify",  # the login's own two-step sign-in
}


# --- scope --------------------------------------------------------------------------------------------------------

def scope() -> Optional[list[int]]:
    """The branch (site) ids the current login is limited to, or None for every branch."""
    # Cached on the request, not on flask.g: g lives in the app context, which can outlive one request.
    key = "camtrack.branch_scope"
    if key not in request.environ:
        user = None
        try:
            user = db.session.get(User, int(get_jwt_identity()))
        except (TypeError, ValueError, RuntimeError):
            user = None
        request.environ[key] = user.branch_ids() if user is not None else None
    return request.environ[key]


def camera_ids(org_id: int) -> Optional[list[int]]:
    sites = scope()
    if sites is None:
        return None
    return [cid for (cid,) in db.session.query(Camera.id).filter(Camera.organization_id == org_id,
                                                                 Camera.site_id.in_(sites or [-1])).all()]


def camera_visible(cam: Optional[Camera]) -> bool:
    sites = scope()
    return cam is not None and (sites is None or cam.site_id in sites)


def restrict_events(query, org_id: int):
    ids = camera_ids(org_id)
    return query if ids is None else query.filter(Event.camera_id.in_(ids or [-1]))


def guard_request():
    """before_request: close every endpoint that is not branch-scoped to branch-limited logins."""
    if not request.path.startswith("/api/") or request.method == "OPTIONS":
        return None
    if request.endpoint in BRANCH_SCOPED or request.endpoint is None:
        return None
    try:
        verify_jwt_in_request(optional=True)
    except Exception:
        return None  # the endpoint's own @jwt_required answers bad tokens
    try:
        has_user = get_jwt_identity() is not None and "org_id" in get_jwt()
    except RuntimeError:
        has_user = False
    if not has_user or scope() is None:
        return None
    return jsonify({"error": "Your login covers only some branches, and this page is for the owner. Ask the owner "
                             "if you need it.", "reason_code": "BRANCH_LIMITED"}), 403


# --- roll-up ------------------------------------------------------------------------------------------------------

def summary(org_id: int, start: datetime, end: datetime, site_ids: Optional[list[int]] = None) -> dict[str, Any]:
    sites_q = Site.query.filter_by(organization_id=org_id)
    if site_ids is not None:
        sites_q = sites_q.filter(Site.id.in_(site_ids or [-1]))
    sites = sites_q.order_by(Site.created_at.asc(), Site.id.asc()).all()
    ids = [s.id for s in sites]
    rows: dict[int, dict[str, Any]] = {
        s.id: {"site_id": s.id, "name": s.name, "cameras": 0, "online": 0, "offline": 0,
               "events": 0, "by_severity": {}, "alerts_sent": 0, "needs_a_look": 0} for s in sites}

    for site_id, status, n in (db.session.query(Camera.site_id, Camera.status, func.count(Camera.id))
                               .filter(Camera.organization_id == org_id, Camera.site_id.in_(ids or [-1]))
                               .group_by(Camera.site_id, Camera.status).all()):
        rows[site_id]["cameras"] += n
        rows[site_id]["online" if status == "online" else "offline"] += n

    base = (db.session.query(Camera.site_id, Event.severity, Event.feedback, func.count(Event.id))
            .join(Camera, Camera.id == Event.camera_id)
            .filter(Event.organization_id == org_id, Camera.site_id.in_(ids or [-1]),
                    Event.occurred_at >= start, Event.occurred_at < end)
            .group_by(Camera.site_id, Event.severity, Event.feedback))
    for site_id, sev, feedback, n in base.all():
        r = rows[site_id]
        r["events"] += n
        r["by_severity"][sev] = r["by_severity"].get(sev, 0) + n
        if sev in ("high", "critical") and feedback is None:
            r["needs_a_look"] += n

    for site_id, n in (db.session.query(Camera.site_id, func.count(func.distinct(AlertDelivery.event_id)))
                       .join(Event, Event.id == AlertDelivery.event_id)
                       .join(Camera, Camera.id == Event.camera_id)
                       .filter(AlertDelivery.organization_id == org_id, AlertDelivery.status == "sent",
                               Camera.site_id.in_(ids or [-1]),
                               Event.occurred_at >= start, Event.occurred_at < end)
                       .group_by(Camera.site_id).all()):
        rows[site_id]["alerts_sent"] = n

    # Totals straight from the event log (not by adding the rows), so the two can be checked against each other.
    ev_q = (Event.query.join(Camera, Camera.id == Event.camera_id)
            .filter(Event.organization_id == org_id, Camera.site_id.in_(ids or [-1]),
                    Event.occurred_at >= start, Event.occurred_at < end))
    totals = {
        "cameras": Camera.query.filter(Camera.organization_id == org_id, Camera.site_id.in_(ids or [-1])).count(),
        "online": Camera.query.filter(Camera.organization_id == org_id, Camera.site_id.in_(ids or [-1]),
                                      Camera.status == "online").count(),
        "events": ev_q.count(),
        "needs_a_look": ev_q.filter(Event.severity.in_(("high", "critical")), Event.feedback.is_(None)).count(),
        "alerts_sent": (db.session.query(func.count(func.distinct(AlertDelivery.event_id)))
                        .join(Event, Event.id == AlertDelivery.event_id)
                        .join(Camera, Camera.id == Event.camera_id)
                        .filter(AlertDelivery.organization_id == org_id, AlertDelivery.status == "sent",
                                Camera.site_id.in_(ids or [-1]),
                                Event.occurred_at >= start, Event.occurred_at < end).scalar() or 0),
    }
    totals["events_per_camera"] = round(totals["events"] / totals["cameras"], 1) if totals["cameras"] else None
    out = list(rows.values())
    for r in out:
        r["by_severity"] = dict(sorted(r["by_severity"].items()))
        r["events_per_camera"] = round(r["events"] / r["cameras"], 1) if r["cameras"] else None
    return {"window_utc": {"start": start.isoformat() + "Z", "end": end.isoformat() + "Z"},
            "branches": out, "totals": totals,
            "adds_up": all(sum(r[k] for r in out) == totals[k] for k in ("cameras", "online", "events", "needs_a_look", "alerts_sent")),
            "source": "Counted from the event log, camera status and alert log for this window."}


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@branches_bp.get("/summary")
@jwt_required()
def branch_summary():
    """Compare branches. ``days`` = 1 (today, the shop's local day), 7 or 30; or ISO ``start``/``end``."""
    from backend.app.alerts import local_day_bounds, org_zone

    org_id = _org_id()
    if str(get_jwt().get("role") or "") not in ("owner", "manager") and scope() is None:
        return jsonify({"error": "Branch comparison is for the owner or a manager."}), 403
    org = db.session.get(Organization, org_id)
    zone = org_zone(org)
    try:
        if request.args.get("start") and request.args.get("end"):
            from datetime import timezone

            start = datetime.fromisoformat(request.args["start"].replace("Z", "+00:00"))
            end = datetime.fromisoformat(request.args["end"].replace("Z", "+00:00"))
            start = start.astimezone(timezone.utc).replace(tzinfo=None) if start.tzinfo else start
            end = end.astimezone(timezone.utc).replace(tzinfo=None) if end.tzinfo else end
        else:
            days = int_arg("days", 1)
            if days not in (1, 7, 30):
                raise ValueError
            today = datetime.now(zone).date()
            start = local_day_bounds(today - timedelta(days=days - 1), zone)[0]
            end = local_day_bounds(today, zone)[1]
    except ValueError:
        return jsonify({"error": "days must be 1, 7 or 30, or give ISO start and end"}), 400
    if end <= start or end - start > timedelta(days=92):
        return jsonify({"error": "The window must be positive and at most 92 days."}), 400
    data = summary(org_id, start, end, scope())
    data["limited_to_branches"] = scope()
    return jsonify(data)


def set_user_branches(org_id: int, actor_id: Optional[int], user: User, site_ids: Optional[list[Any]]) -> Optional[str]:
    if user.role == "owner":
        return "The owner always sees every branch."
    if site_ids is None:
        user.site_ids = None
        detail = "every branch"
    else:
        try:
            wanted = sorted({int(x) for x in site_ids})
        except (TypeError, ValueError):
            return "site_ids must be a list of branch ids, or null for every branch."
        if not wanted:
            return "Choose at least one branch, or null for every branch."
        found = {s.id for s in Site.query.filter(Site.organization_id == org_id, Site.id.in_(wanted)).all()}
        if found != set(wanted):
            return "One of those branches is not in this account."
        user.site_ids = wanted
        detail = "branches " + ", ".join(str(x) for x in wanted)
    db.session.add(AuditLog(organization_id=org_id, user_id=actor_id, action="USER_BRANCHES_SET",
                            detail=f"{user.email} can now see {detail}"))
    return None

