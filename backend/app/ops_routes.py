"""Phase 5: POS Exception Matching, Scheduled AI Spot Checks, and Multi-Branch Benchmarks."""

import csv
from datetime import datetime, timedelta, timezone
import io
from typing import Any
import uuid

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.frames import frame_from_request
from backend.app.models import AuditLog, Camera, Event, PosException, ShiftCheckIn, Site, SpotCheck, StaffMember
from edge_core.health import compute_brightness
from edge_core.pos_connectors import parse_petpooja_webhook, parse_tally_vouchers_xml
from edge_core.stream import encode_jpeg

ops_bp = Blueprint("ops", __name__, url_prefix="/api")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@ops_bp.post("/pos/import")
@jwt_required()
def import_pos_exceptions():
    """Import POS billing exceptions (CSV or JSON) and match them to nearby camera events."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    site_id = payload.get("site_id")
    site = (
        Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
        if site_id
        else Site.query.filter_by(organization_id=org_id).first()
    )
    if not site:
        return jsonify({"error": "Site not found in organization"}), 404

    rows: list[dict[str, Any]] = []
    if payload.get("csv_text"):
        reader = csv.DictReader(io.StringIO(payload["csv_text"].strip()))
        for r in reader:
            rows.append(dict(r))
    elif isinstance(payload.get("exceptions"), list):
        rows = payload["exceptions"]
    else:
        return jsonify({"error": "Provide csv_text or exceptions list"}), 400

    site_cameras = Camera.query.filter_by(organization_id=org_id, site_id=site.id).all()
    cam_ids = [c.id for c in site_cameras]

    created: list[dict[str, Any]] = []
    for row in rows:
        ext_ref = str(row.get("receipt_id") or row.get("external_ref") or f"BILL-{uuid.uuid4().hex[:6]}")
        exc_type = str(row.get("exception_type") or "void").strip()
        amount = float(row.get("amount_rupees") or 0.0)
        ts_raw = row.get("occurred_at")
        try:
            occ = datetime.fromisoformat(str(ts_raw).replace("Z", "")) if ts_raw else _utcnow()
        except ValueError:
            occ = _utcnow()

        # Match nearest event within +/- 10 minutes on cameras at this site
        matched_evt = None
        if cam_ids:
            window_start = occ - timedelta(minutes=10)
            window_end = occ + timedelta(minutes=10)
            matched_evt = (
                Event.query.filter(
                    Event.organization_id == org_id,
                    Event.camera_id.in_(cam_ids),
                    Event.occurred_at >= window_start,
                    Event.occurred_at <= window_end,
                )
                .order_by(Event.occurred_at.desc())
                .first()
            )

        rec = PosException(
            organization_id=org_id,
            site_id=site.id,
            camera_id=matched_evt.camera_id if matched_evt else (cam_ids[0] if cam_ids else None),
            external_ref=ext_ref,
            exception_type=exc_type,
            amount_rupees=amount,
            occurred_at=occ,
            matched_event_id=matched_evt.id if matched_evt else None,
        )
        db.session.add(rec)
        db.session.flush()
        created.append(rec.to_dict())

    db.session.commit()
    return jsonify({"imported": len(created), "exceptions": created}), 201


@ops_bp.get("/pos/exceptions")
@jwt_required()
def list_pos_exceptions():
    org_id = _org_id()
    items = PosException.query.filter_by(organization_id=org_id).order_by(PosException.occurred_at.desc()).limit(100).all()
    total_rupees = round(sum(i.amount_rupees for i in items), 2)
    matched_count = sum(1 for i in items if i.matched_event_id is not None)
    confirmed_count = sum(1 for i in items if i.review_status == "confirmed")
    dismissed_count = sum(1 for i in items if i.review_status == "dismissed")
    pending_count = sum(1 for i in items if i.review_status == "pending_review")
    reviewed_total = confirmed_count + dismissed_count
    false_flag_rate_pct = round((dismissed_count / reviewed_total) * 100.0, 1) if reviewed_total > 0 else None
    return jsonify(
        {
            "exceptions": [i.to_dict() for i in items],
            "total_rupees": total_rupees,
            "matched_count": matched_count,
            "confirmed_count": confirmed_count,
            "dismissed_count": dismissed_count,
            "pending_count": pending_count,
            "false_flag_rate_pct": false_flag_rate_pct,
        }
    )


@ops_bp.patch("/pos/exceptions/<int:exc_id>/review")
@jwt_required()
def review_pos_exception(exc_id: int):
    """Human reviewer confirms or dismisses a data-matched POS/gate exception."""
    org_id = _org_id()
    rec = PosException.query.filter_by(id=exc_id, organization_id=org_id).first()
    if not rec:
        return jsonify({"error": "POS exception not found"}), 404
    payload = request.get_json(silent=True) or {}
    status = str(payload.get("review_status") or "").strip().lower()
    if status not in ("confirmed", "dismissed", "pending_review"):
        return jsonify({"error": "review_status must be 'confirmed', 'dismissed', or 'pending_review'"}), 400
    rec.review_status = status
    rec.review_notes = str(payload.get("review_notes") or "").strip()[:255] or None
    rec.reviewed_at = _utcnow() if status != "pending_review" else None
    db.session.add(
        AuditLog(
            organization_id=org_id,
            action="REVIEW_POS_EXCEPTION",
            detail=f"Exception #{rec.id} ({rec.external_ref}) marked {status}",
        )
    )
    db.session.commit()
    return jsonify(rec.to_dict())


@ops_bp.post("/spot-checks/run")
@jwt_required()
def run_spot_check():
    """Run an AI visual SOP spot check (open/closed/staffed) on a camera."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    cam_id = payload.get("camera_id")
    cam = Camera.query.filter_by(id=cam_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    check_name = (payload.get("check_name") or "Morning Shutter Open").strip()
    expected_state = (payload.get("expected_state") or "open").strip()

    frame, err = frame_from_request(cam, payload)
    if err:
        return err

    brightness = round(compute_brightness(frame), 1)
    if expected_state == "open":
        passed = brightness >= 45.0
        detail = f"Lights/shutter {'open' if passed else 'still dark'} (brightness {brightness})"
    elif expected_state == "closed":
        passed = brightness < 45.0
        detail = f"Premises {'dark/closed as expected' if passed else 'still lit after hours'} (brightness {brightness})"
    else:
        passed = brightness >= 40.0
        detail = f"Counter visibility {'OK' if passed else 'poor'} (brightness {brightness})"

    status = "pass" if passed else "fail"
    storage = current_app.config["STORAGE"]
    snap_path = storage.save_bytes(
        f"org_{org_id}/spot_checks/{uuid.uuid4().hex}.jpg",
        encode_jpeg(frame, quality=85),
    )

    sc = SpotCheck(
        organization_id=org_id,
        site_id=cam.site_id,
        camera_id=cam.id,
        check_name=check_name,
        expected_state=expected_state,
        status=status,
        brightness=brightness,
        detail=detail,
        snapshot_path=snap_path,
        checked_at=_utcnow(),
    )
    db.session.add(sc)
    db.session.commit()
    return jsonify({"spot_check": sc.to_dict()}), 201


@ops_bp.get("/spot-checks")
@jwt_required()
def list_spot_checks():
    org_id = _org_id()
    checks = SpotCheck.query.filter_by(organization_id=org_id).order_by(SpotCheck.checked_at.desc()).limit(50).all()
    passed = sum(1 for c in checks if c.status == "pass")
    pass_rate = round((passed / len(checks)) * 100.0, 1) if checks else None
    return jsonify({"spot_checks": [c.to_dict() for c in checks], "pass_rate_pct": pass_rate})


@ops_bp.get("/benchmarks/sites")
@jwt_required()
def site_benchmarks():
    """Rank all sites in the organization by uptime, SOP compliance, and POS leakage."""
    org_id = _org_id()
    sites = Site.query.filter_by(organization_id=org_id).all()
    ranked: list[dict[str, Any]] = []

    for s in sites:
        cams = Camera.query.filter_by(organization_id=org_id, site_id=s.id).all()
        online = sum(1 for c in cams if c.status == "online")
        uptime_pct = round((online / len(cams)) * 100.0, 1) if cams else None

        checks = SpotCheck.query.filter_by(organization_id=org_id, site_id=s.id).all()
        passed = sum(1 for ch in checks if ch.status == "pass")
        sop_pct = round((passed / len(checks)) * 100.0, 1) if checks else None

        pos_items = PosException.query.filter_by(organization_id=org_id, site_id=s.id).all()
        pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)

        ranked.append(
            {
                "site_id": s.id,
                "site_name": s.name,
                "address": s.address or "",
                "cameras_count": len(cams),
                "uptime_pct": uptime_pct,
                "sop_pass_pct": sop_pct,
                "pos_exceptions_rupees": pos_rupees,
            }
        )

    # Ranked by measured values only; sites without data sort last. No blended score is invented.
    ranked.sort(key=lambda x: (x["sop_pass_pct"] is not None, x["sop_pass_pct"] or 0.0,
                               x["uptime_pct"] is not None, x["uptime_pct"] or 0.0), reverse=True)
    return jsonify({"benchmarks": ranked})


@ops_bp.post("/pos/tally-xml")
@jwt_required()
def import_tally_xml():
    """Import Tally Prime Voucher XML and store flagged exceptions."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    xml_text = (payload.get("xml_text") or "").strip()
    if not xml_text:
        return jsonify({"error": "xml_text is required"}), 400

    site_id = payload.get("site_id")
    site = (
        Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
        if site_id
        else Site.query.filter_by(organization_id=org_id).first()
    )
    if not site:
        return jsonify({"error": "Site not found"}), 404

    parsed = parse_tally_vouchers_xml(xml_text)
    created = []
    for item in parsed:
        pe = PosException(
            organization_id=org_id,
            site_id=site.id,
            exception_type=item["exception_type"],
            amount_rupees=item["amount"],
            external_ref=item["voucher_number"] or item["voucher_type"] or "TALLY",
            occurred_at=_utcnow(),
        )
        db.session.add(pe)
        db.session.flush()
        created.append(pe.to_dict())
    db.session.commit()
    return jsonify({"imported_count": len(created), "exceptions": created}), 201


@ops_bp.post("/pos/petpooja-webhook")
@jwt_required()
def petpooja_pos_webhook():
    """Ingest a Petpooja restaurant POS event and record exceptions (void / high_discount / no_sale)."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    site = Site.query.filter_by(organization_id=org_id).first()
    if not site:
        return jsonify({"error": "Site not found"}), 404

    norm = parse_petpooja_webhook(payload)
    if not norm["is_exception"]:
        return jsonify({"recorded": False, "parsed": norm}), 200

    pe = PosException(
        organization_id=org_id,
        site_id=site.id,
        exception_type=norm["exception_type"],
        amount_rupees=norm["amount"],
        external_ref=norm["order_id"] or "PETPOOJA",
        occurred_at=_utcnow(),
    )
    db.session.add(pe)
    db.session.commit()
    return jsonify({"recorded": True, "exception": pe.to_dict()}), 201


@ops_bp.get("/alerts/verification-queue")
@jwt_required()
def human_verification_queue():
    """List unverified high-severity events awaiting operator/manager confirmation."""
    org_id = _org_id()
    pending = (
        Event.query.filter(
            Event.organization_id == org_id,
            Event.severity == "high",
            Event.feedback.is_(None),
        )
        .order_by(Event.occurred_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({"pending_count": len(pending), "queue": [e.to_dict() for e in pending]})


@ops_bp.post("/alerts/<int:event_id>/verify")
@jwt_required()
def human_verify_alert(event_id: int):
    """Operator confirms ('confirmed') or dismisses ('false_alarm') a queued alert."""
    org_id = _org_id()
    evt = Event.query.filter_by(id=event_id, organization_id=org_id).first()
    if not evt:
        return jsonify({"error": "Event not found"}), 404

    payload = request.get_json(silent=True) or {}
    verdict = (payload.get("verdict") or "").strip().lower()
    if verdict not in ("confirmed", "false_alarm"):
        return jsonify({"error": "verdict must be 'confirmed' or 'false_alarm'"}), 400

    evt.feedback = "up" if verdict == "confirmed" else "down"
    db.session.commit()
    return jsonify({"event_id": evt.id, "verdict": verdict, "escalate_to_owner": verdict == "confirmed"})


# ── Phase 6: Consent-Based Staff Roster & Time-at-Post Summaries ──────────────

@ops_bp.get("/staff/roster")
@jwt_required()
def list_staff_roster():
    org_id = _org_id()
    members = StaffMember.query.filter_by(organization_id=org_id).order_by(StaffMember.id.desc()).all()
    return jsonify(
        {
            "roster": [m.to_dict() for m in members],
            "policy_note": "Opt-in badge/QR/roster presence only. No face recognition or per-employee efficiency scores.",
        }
    )


@ops_bp.post("/staff/roster")
@jwt_required()
def create_staff_member():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    name = str(payload.get("name") or "").strip()[:120]
    badge_code = str(payload.get("badge_code") or "").strip().upper()[:64]
    if not name or not badge_code:
        return jsonify({"error": "name and badge_code are required"}), 400
    site_id = payload.get("site_id")
    if site_id is not None:
        if not Site.query.filter_by(id=int(site_id), organization_id=org_id).first():
            return jsonify({"error": "Site not found"}), 404
    consent = bool(payload.get("consent_granted", False))
    member = StaffMember(
        organization_id=org_id,
        site_id=int(site_id) if site_id is not None else None,
        name=name,
        badge_code=badge_code,
        assigned_zone_type=str(payload.get("assigned_zone_type") or "counter").strip()[:32],
        consent_granted=consent,
        consent_recorded_at=_utcnow() if consent else None,
    )
    db.session.add(member)
    db.session.add(
        AuditLog(
            organization_id=org_id,
            action="STAFF_ROSTER_ADD",
            detail=f"Added staff badge '{badge_code}' (consent_granted={consent})",
        )
    )
    db.session.commit()
    return jsonify(member.to_dict()), 201


@ops_bp.post("/staff/checkin")
@jwt_required()
def staff_checkin():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    staff_id = payload.get("staff_id")
    badge_code = str(payload.get("badge_code") or "").strip().upper()
    member = (
        StaffMember.query.filter_by(id=int(staff_id), organization_id=org_id).first()
        if staff_id is not None
        else StaffMember.query.filter_by(badge_code=badge_code, organization_id=org_id).first()
    )
    if not member:
        return jsonify({"error": "Staff member not found"}), 404
    if not member.consent_granted:
        return jsonify({"error": "Opt-in consent is required before badge/QR shift matching"}), 403

    method = str(payload.get("method") or "badge").strip().lower()
    if method not in ("badge", "qr", "roster"):
        method = "badge"

    cam_id = payload.get("camera_id")
    if cam_id is not None:
        if not Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first():
            return jsonify({"error": "Camera not found"}), 404

    ci = ShiftCheckIn(
        organization_id=org_id,
        staff_id=member.id,
        site_id=member.site_id,
        camera_id=int(cam_id) if cam_id is not None else None,
        method=method,
        checked_in_at=_utcnow(),
    )
    db.session.add(ci)
    db.session.commit()
    return jsonify(ci.to_dict()), 201


@ops_bp.post("/staff/checkout")
@jwt_required()
def staff_checkout():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    checkin_id = payload.get("checkin_id")
    ci = ShiftCheckIn.query.filter_by(id=int(checkin_id), organization_id=org_id).first() if checkin_id else None
    if not ci:
        return jsonify({"error": "Shift check-in not found"}), 404
    if ci.checked_out_at is None:
        ci.checked_out_at = _utcnow()
        db.session.commit()
    return jsonify(ci.to_dict())


@ops_bp.get("/staff/shift-summary")
@jwt_required()
def staff_shift_summary():
    """Per-shift time-at-post vs. away-from-post summary matched with anonymous zone observations (no efficiency score)."""
    org_id = _org_id()
    hours = max(1, min(168, request.args.get("hours", default=24, type=int)))
    now = _utcnow()
    since = now - timedelta(hours=hours)

    shifts = (
        ShiftCheckIn.query.filter(
            ShiftCheckIn.organization_id == org_id,
            ShiftCheckIn.checked_in_at >= since,
        )
        .order_by(ShiftCheckIn.checked_in_at.desc())
        .all()
    )

    summaries: list[dict[str, Any]] = []
    for sh in shifts:
        end_ts = sh.checked_out_at or now
        shift_minutes = max(0.0, round((end_ts - sh.checked_in_at).total_seconds() / 60.0, 1))

        obs_query = Event.query.filter(
            Event.organization_id == org_id,
            Event.type == "service_observation",
            Event.occurred_at >= sh.checked_in_at,
            Event.occurred_at <= end_ts,
        )
        if sh.camera_id is not None:
            obs_query = obs_query.filter(Event.camera_id == sh.camera_id)
        obs = obs_query.all()

        present_samples = sum(1 for e in obs if int((e.meta_json or {}).get("counter_zone_people") or 0) > 0)
        away_samples = sum(1 for e in obs if int((e.meta_json or {}).get("counter_zone_people") or 0) == 0)
        total_samples = present_samples + away_samples

        if total_samples > 0:
            time_at_post = round(shift_minutes * (present_samples / total_samples), 1)
            away_from_post = round(shift_minutes - time_at_post, 1)
        else:
            time_at_post = None
            away_from_post = None

        summaries.append(
            {
                "checkin_id": sh.id,
                "staff_id": sh.staff_id,
                "staff_name": sh.staff.name if sh.staff else None,
                "badge_code": sh.staff.badge_code if sh.staff else None,
                "method": sh.method,
                "camera_id": sh.camera_id,
                "checked_in_at": sh.checked_in_at.isoformat() + "Z",
                "checked_out_at": sh.checked_out_at.isoformat() + "Z" if sh.checked_out_at else None,
                "shift_minutes": shift_minutes,
                "time_at_post_minutes": time_at_post,
                "away_from_post_minutes": away_from_post,
                "zone_samples_present": present_samples,
                "zone_samples_away": away_samples,
            }
        )

    return jsonify(
        {
            "summaries": summaries,
            "policy_note": "Presence and time-at-post only (opt-in badge/QR/roster). No face recognition or per-employee efficiency score.",
        }
    )
