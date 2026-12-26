"""Phase 13: pilots. A shop joins a pilot, CamTrack measures what happens there, and the owner downloads a report.

What a pilot measures, from records the app already keeps (nothing is estimated):
- per feature: alerts, how many the shop rated useful / false alarm, precision, and false alerts per camera per day
  over the hours each camera was online (same rules as /api/accuracy/live-run);
- setup time (sign-up and first camera added, to the first camera seen online), alert delivery time per channel,
  camera uptime;
- use: which shop-local days each login used the app and which parts (only recorded while the pilot is active, and
  only the day and the part: no pages, times or contents), and sign-ins;
- the weekly check-in: how useful (1-5), would you pay (yes / maybe / no) and, if the owner types one, a monthly price.

The report the owner downloads has a shop code instead of the shop's name, cameras numbered instead of named, and no
footage, people, e-mail addresses, camera addresses or passwords. Comments are left out unless the owner includes them.
``scripts/pilot_promotion.py`` combines several shops' reports and applies the status gates (edge_core/pilot.py).

Routes (roles.py): GET /api/pilot (anyone in the shop), GET /api/pilot/scorecard (manager or owner),
POST /api/pilot/checkin (manager or owner), POST /api/pilot/enroll, POST /api/pilot/end, GET /api/pilot/report (owner).
"""

from __future__ import annotations

import logging
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from backend.app.accuracy_routes import SEVERITY_RANK, coverage_hours
from backend.app.extensions import db
from backend.app.metric_catalogue import metric
from backend.app.models import (
    AlertDelivery,
    AuditLog,
    Camera,
    CameraStatusChange,
    Event,
    Organization,
    PilotActivity,
    PilotCheckin,
    PilotEnrollment,
)
from backend.app.validation import BadInput
from edge_core.accuracy import NOTICE_TYPES, REAL_MIN_LIVE_HOURS, false_alerts_per_day, percentile
from edge_core.feature_registry import feature_id_for_path, get_feature
from edge_core.pilot import PILOT_MIN_DAYS, REPORT_SCHEMA, checksum

log = logging.getLogger(__name__)
pilot_bp = Blueprint("pilot", __name__, url_prefix="/api/pilot")

PILOT_MAX_DAYS = 90
CONSENT_VERSION = "2026-12-v1"
CONSENT_TEXT = (
    "While this pilot runs, CamTrack records which days each login uses the app and which parts of it (only the day "
    "and the part, not pages, times or what was looked at). Your pilot report holds counts and measured figures: "
    "alerts and your ratings, setup and delivery times, camera uptime, these daily-use records and your weekly "
    "answers. It names the shop by a code, numbers the cameras instead of naming them, and holds no footage, people, "
    "e-mail addresses, camera addresses or passwords. Nothing is sent anywhere: you download the report and decide "
    "who gets it. You can end the pilot at any time; the records are deleted with the account."
)
WOULD_PAY = ("yes", "maybe", "no")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _user_id() -> Optional[int]:
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def _zone(org: Organization) -> ZoneInfo:
    try:
        return ZoneInfo(org.timezone or "Asia/Kolkata")
    except ZoneInfoNotFoundError:
        return ZoneInfo("Asia/Kolkata")


def _audit(org_id: int, action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action=action, detail=detail[:255]))


def active_enrollment(org_id: int) -> Optional[PilotEnrollment]:
    return (PilotEnrollment.query.filter_by(organization_id=org_id, ended_at=None)
            .order_by(PilotEnrollment.id.desc()).first())


def latest_enrollment(org_id: int) -> Optional[PilotEnrollment]:
    return PilotEnrollment.query.filter_by(organization_id=org_id).order_by(PilotEnrollment.id.desc()).first()


# -- recording use while a pilot is active ----------------------------------------------------------------------
_ACTIVE_TTL_S = 60.0
# org id -> (expires at, (shop time zone, pilot shop code) while a pilot is active, else None)
_active_cache: dict[int, tuple[float, Optional[tuple[str, str]]]] = {}
# rows already written, keyed by the pilot's random shop code: ids can be reused after an account is closed
_written: set[tuple[str, int, date, str]] = set()


def forget_org(org_id: int) -> None:
    _active_cache.pop(org_id, None)


def reset_caches() -> None:
    """A new app (or a new test database) starts with nothing cached."""
    _active_cache.clear()
    _written.clear()


def _active_zone(org_id: int) -> Optional[tuple[str, str]]:
    hit = _active_cache.get(org_id)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    found = None
    enr = active_enrollment(org_id)
    if enr is not None:
        org = db.session.get(Organization, org_id)
        found = ((org.timezone or "Asia/Kolkata"), enr.shop_code) if org else None
    _active_cache[org_id] = (time.monotonic() + _ACTIVE_TTL_S, found)
    return found


def record_activity(response):
    """after_request: one row per login, shop-local day and feature, only for shops with an active pilot.
    Never changes or fails the response. The app only refreshes data while its tab is visible, so an open but
    hidden tab does not count as use."""
    try:
        if response.status_code >= 400 or not request.path.startswith("/api/"):
            return response
        claims = getattr(g, "_jwt_extended_jwt", None)
        if not claims or claims.get("type") != "access" or "org_id" not in claims:
            return response
        org_id, user_id = int(claims["org_id"]), int(claims["sub"])
        active = _active_zone(org_id)
        if active is None:
            return response
        zone, shop_code = active
        try:
            day = datetime.now(ZoneInfo(zone)).date()
        except ZoneInfoNotFoundError:
            day = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        feature = feature_id_for_path(request.path) or "app"
        key = (shop_code, user_id, day, feature)
        if key in _written:
            return response
        try:
            with db.engine.begin() as conn:
                conn.execute(PilotActivity.__table__.insert().values(
                    organization_id=org_id, user_id=user_id, day=day, feature_id=feature[:48]))
        except IntegrityError:
            pass  # already recorded (another process, or before this process started)
        if len(_written) > 50_000:
            _written.clear()
        _written.add(key)
    except Exception:  # noqa: BLE001 - recording use must never break the app
        log.debug("pilot activity not recorded", exc_info=True)
    return response


# -- the scorecard -----------------------------------------------------------------------------------------------
def _window(enr: PilotEnrollment, now: datetime) -> tuple[datetime, datetime]:
    end = min(enr.ended_at or now, now)
    return enr.started_at, max(end, enr.started_at)


def _minutes(a: Optional[datetime], b: Optional[datetime]) -> Optional[float]:
    if a is None or b is None or b < a:
        return None
    return round((b - a).total_seconds() / 60.0, 1)


def build_scorecard(org: Organization, enr: PilotEnrollment, *, anonymise: bool) -> dict[str, Any]:
    now = _now()
    start, end = _window(enr, now)
    cams = Camera.query.filter_by(organization_id=org.id).order_by(Camera.id).all()
    label = {c.id: (f"Camera {i}" if anonymise else c.name) for i, c in enumerate(cams, start=1)}
    changes = (CameraStatusChange.query.filter(CameraStatusChange.organization_id == org.id,
                                               CameraStatusChange.changed_at < end)
               .order_by(CameraStatusChange.id).all())
    cov = {c.id: coverage_hours([x for x in changes if x.camera_id == c.id], c.status, c.created_at, start, end)
           for c in cams}

    events = Event.query.filter(Event.organization_id == org.id, Event.occurred_at >= start,
                                Event.occurred_at < end).all()
    by_feature: dict[str, dict[int, list[Event]]] = {}
    for e in events:
        if e.type in NOTICE_TYPES or SEVERITY_RANK.get(e.severity, 2) < SEVERITY_RANK["medium"]:
            continue
        m = metric(e.type)
        fid = m["feature"] if m else f"unmapped:{e.type}"
        by_feature.setdefault(fid, {}).setdefault(e.camera_id, []).append(e)

    features: dict[str, Any] = {}
    for fid, per_cam in sorted(by_feature.items()):
        cam_rows, tot = [], {"alerts": 0, "rated_correct": 0, "rated_wrong": 0}
        for cam_id, evs in sorted(per_cam.items()):
            up = sum(1 for e in evs if e.feedback == "up")
            down = sum(1 for e in evs if e.feedback == "down")
            online = cov.get(cam_id, {}).get("online", 0.0)
            cam_rows.append({"camera": label.get(cam_id, "Camera ?"), "online_hours": round(online, 2),
                             "alerts": len(evs), "rated_correct": up, "rated_wrong": down,
                             "unrated": len(evs) - up - down,
                             # a per-day rate from minutes online is noise (1 false alert in 4 s reads as 30,000
                             # a day), so it is given only after the camera was online as long as the gate needs
                             "false_alerts_per_day": (false_alerts_per_day(down, online)
                                                      if up + down and online >= REAL_MIN_LIVE_HOURS else None)})
            tot["alerts"] += len(evs)
            tot["rated_correct"] += up
            tot["rated_wrong"] += down
        rated = tot["rated_correct"] + tot["rated_wrong"]
        features[fid] = {"name": (get_feature(fid) or {}).get("name") or fid, **tot, "unrated": tot["alerts"] - rated,
                         "precision": round(tot["rated_correct"] / rated, 4) if rated else None,
                         "types": sorted({e.type for evs in per_cam.values() for e in evs}),
                         "cameras": cam_rows}

    first_added = min((c.created_at for c in cams if c.created_at), default=None)
    first_online = (db.session.query(db.func.min(CameraStatusChange.changed_at))
                    .filter(CameraStatusChange.organization_id == org.id, CameraStatusChange.status == "online")
                    .scalar())
    setup = {"signup_to_first_camera_online_min": _minutes(org.created_at, first_online),
             "first_camera_added_to_online_min": _minutes(first_added, first_online),
             "note": "From the account's sign-up and the first camera added to the first time a camera was seen online."}

    deliveries = AlertDelivery.query.filter(AlertDelivery.organization_id == org.id, AlertDelivery.kind == "alert",
                                            AlertDelivery.created_at >= start, AlertDelivery.created_at < end).all()
    channels: dict[str, Any] = {}
    for ch in sorted({d.channel_type or "unknown" for d in deliveries}):
        ds = [d for d in deliveries if (d.channel_type or "unknown") == ch]
        lat = [d.latency_s for d in ds if d.status == "sent" and isinstance(d.latency_s, (int, float))]
        channels[ch] = {s: sum(1 for d in ds if d.status == s) for s in ("sent", "failed", "suppressed", "pending")}
        channels[ch].update({"latency_s_p50": percentile(lat, 50), "latency_s_p95": percentile(lat, 95),
                             "latency_samples": len(lat)})

    up_rows, tot_h = [], {"online": 0.0, "not_online": 0.0, "unknown": 0.0}
    for c in cams:
        h = cov[c.id]
        total = sum(h.values())
        up_rows.append({"camera": label[c.id], "online_hours": round(h["online"], 2),
                        "not_online_hours": round(h["not_online"], 2), "unknown_hours": round(h["unknown"], 2),
                        "online_share": round(h["online"] / total, 4) if total else None})
        for k in tot_h:
            tot_h[k] += h[k]
    all_h = sum(tot_h.values())

    zone = _zone(org)
    first_day = start.replace(tzinfo=timezone.utc).astimezone(zone).date()
    last_day = end.replace(tzinfo=timezone.utc).astimezone(zone).date()
    acts = PilotActivity.query.filter(PilotActivity.organization_id == org.id, PilotActivity.day >= first_day,
                                      PilotActivity.day <= last_day).all()
    user_days: dict[int, set[date]] = {}
    feature_days: dict[str, set[date]] = {}
    for a in acts:
        user_days.setdefault(a.user_id, set()).add(a.day)
        feature_days.setdefault(a.feature_id, set()).add(a.day)
    weeks = []
    week_start = first_day
    while week_start <= last_day:
        week_end = week_start + timedelta(days=6)
        users = sum(1 for ds in user_days.values() if any(week_start <= d <= week_end for d in ds))
        weeks.append({"week_start": week_start.isoformat(), "active_logins": users})
        week_start = week_end + timedelta(days=1)
    sign_ins = AuditLog.query.filter(AuditLog.organization_id == org.id, AuditLog.action.in_(("LOGIN", "MFA_LOGIN")),
                                     AuditLog.created_at >= start, AuditLog.created_at < end).count()
    usage = {"active_logins": len(user_days),
             "active_days_per_login": sorted((len(ds) for ds in user_days.values()), reverse=True),
             "days_with_any_use": len({d for ds in user_days.values() for d in ds}),
             "weekly": weeks, "sign_ins": sign_ins,
             "feature_days": {f: len(ds) for f, ds in sorted(feature_days.items())},
             "note": "A day counts when a signed-in person had CamTrack open (it refreshes only while visible)."}

    checkins = PilotCheckin.query.filter_by(enrollment_id=enr.id).order_by(PilotCheckin.id).all()
    window_days = round((end - start).total_seconds() / 86400.0, 2)
    return {
        "pilot": {**enr.to_dict(), "window_start": _iso(start), "window_end": _iso(end), "window_days": window_days,
                  "active": enr.ended_at is None, "min_days": PILOT_MIN_DAYS},
        "business_type": org.business_type, "timezone": org.timezone or "Asia/Kolkata", "cameras": len(cams),
        "features": features, "setup": setup, "delivery": channels,
        "uptime": {"cameras": up_rows, "online_share": round(tot_h["online"] / all_h, 4) if all_h else None},
        "usage": usage, "checkins": [c.to_dict() for c in checkins],
        "note": "Only alerts rated useful / false alarm count towards precision. False alerts per day are per camera, "
                "over the hours it was online. Medium, high and critical alerts count; camera notices do not.",
    }


# -- routes -------------------------------------------------------------------------------------------------------
@pilot_bp.get("")
@jwt_required()
def status():
    org_id = _org_id()
    history = PilotEnrollment.query.filter_by(organization_id=org_id).order_by(PilotEnrollment.id.desc()).all()
    act = next((e for e in history if e.ended_at is None), None)
    return jsonify({"active": act.to_dict() if act else None, "history": [e.to_dict() for e in history],
                    "consent_text": CONSENT_TEXT, "consent_version": CONSENT_VERSION,
                    "min_days": PILOT_MIN_DAYS, "max_days": PILOT_MAX_DAYS})


@pilot_bp.post("/enroll")
@jwt_required()
def enroll():
    org_id = _org_id()
    body = request.get_json(silent=True) or {}
    if body.get("consent") is not True:
        raise BadInput("consent", "Tick the box to agree to what the pilot records.")
    days = body.get("planned_days")
    if not isinstance(days, int) or isinstance(days, bool):
        raise BadInput("planned_days", "planned_days must be a whole number of days")
    if not PILOT_MIN_DAYS <= days <= PILOT_MAX_DAYS:
        raise BadInput("planned_days", f"A pilot runs {PILOT_MIN_DAYS} to {PILOT_MAX_DAYS} days.")
    if active_enrollment(org_id) is not None:
        return jsonify({"error": "A pilot is already running. End it before starting another.",
                        "reason_code": "PILOT_ACTIVE"}), 409
    for _ in range(5):
        code = "P-" + secrets.token_hex(3).upper()
        if not PilotEnrollment.query.filter_by(shop_code=code).first():
            break
    enr = PilotEnrollment(organization_id=org_id, shop_code=code, planned_days=days, started_at=_now(),
                          consent_version=CONSENT_VERSION, consented_by_user_id=_user_id())
    db.session.add(enr)
    _audit(org_id, "PILOT_STARTED", f"pilot {code} for {days} days; consent {CONSENT_VERSION}")
    db.session.commit()
    forget_org(org_id)
    return jsonify({"active": enr.to_dict()}), 201


@pilot_bp.post("/end")
@jwt_required()
def end():
    org_id = _org_id()
    enr = active_enrollment(org_id)
    if enr is None:
        return jsonify({"error": "No pilot is running.", "reason_code": "NO_PILOT"}), 409
    enr.ended_at = _now()
    days = (enr.ended_at - enr.started_at).total_seconds() / 86400.0
    _audit(org_id, "PILOT_ENDED", f"pilot {enr.shop_code} ended after {days:.1f} days")
    db.session.commit()
    forget_org(org_id)
    return jsonify({"ended": enr.to_dict()})


@pilot_bp.get("/scorecard")
@jwt_required()
def scorecard():
    org = db.session.get(Organization, _org_id())
    enr = latest_enrollment(org.id)
    if enr is None:
        return jsonify({"error": "This shop has not joined a pilot.", "reason_code": "NO_PILOT"}), 404
    return jsonify(build_scorecard(org, enr, anonymise=False))


@pilot_bp.post("/checkin")
@jwt_required()
def checkin():
    org_id = _org_id()
    enr = active_enrollment(org_id)
    if enr is None:
        return jsonify({"error": "Check-ins are taken while a pilot is running.", "reason_code": "NO_PILOT"}), 409
    body = request.get_json(silent=True) or {}
    useful = body.get("usefulness")
    if not isinstance(useful, int) or isinstance(useful, bool) or not 1 <= useful <= 5:
        raise BadInput("usefulness", "usefulness must be a whole number from 1 to 5")
    pay = body.get("would_pay")
    if pay not in WOULD_PAY:
        raise BadInput("would_pay", "would_pay must be yes, maybe or no")
    price = body.get("monthly_price_inr")
    if price in ("", None):
        price = None
    elif not isinstance(price, int) or isinstance(price, bool) or not 0 <= price <= 1_000_000:
        raise BadInput("monthly_price_inr", "monthly_price_inr must be a whole number of rupees (0 to 10,00,000)")
    comment = body.get("comment")
    if comment is not None and not isinstance(comment, str):
        raise BadInput("comment", "comment must be text")
    comment = (comment or "").strip()[:1000] or None
    row = PilotCheckin(organization_id=org_id, enrollment_id=enr.id, user_id=_user_id(), usefulness=useful,
                       would_pay=pay, monthly_price_inr=price, comment=comment)
    db.session.add(row)
    db.session.commit()
    return jsonify({"checkin": row.to_dict()}), 201


@pilot_bp.get("/report")
@jwt_required()
def report():
    org = db.session.get(Organization, _org_id())
    enr = latest_enrollment(org.id)
    if enr is None:
        return jsonify({"error": "This shop has not joined a pilot.", "reason_code": "NO_PILOT"}), 404
    include_comments = request.args.get("include_comments") in ("1", "true", "yes")
    card = build_scorecard(org, enr, anonymise=True)
    pilot = card.pop("pilot")
    checkins = card.pop("checkins")
    if not include_comments:
        for c in checkins:
            c.pop("comment", None)
    for c in checkins:
        c.pop("id", None)
    out = {"schema": REPORT_SCHEMA, "generated_at": _iso(_now()), "shop_code": enr.shop_code,
           "pilot": {k: pilot[k] for k in ("started_at", "planned_days", "ended_at", "window_start", "window_end",
                                           "window_days", "active", "consent_version")},
           **card, "checkins": checkins, "comments_included": include_comments}
    out["checksum"] = checksum(out)
    _audit(org.id, "PILOT_REPORT_DOWNLOADED",
           f"pilot {enr.shop_code} report{' with comments' if include_comments else ''}")
    db.session.commit()
    return jsonify(out)
