"""Phase 5: POS Exception Matching, Scheduled AI Spot Checks, and Multi-Branch Benchmarks."""

import csv
from datetime import datetime, timedelta, timezone
import io
from typing import Any
import uuid

import cv2
import numpy as np
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Event, PosException, Site, SpotCheck
from edge_core.crypto import decrypt_secret
from edge_core.health import compute_brightness
from edge_core.pos_connectors import parse_petpooja_webhook, parse_tally_vouchers_xml
from edge_core.stream import encode_jpeg, grab_snapshot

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
    return jsonify(
        {
            "exceptions": [i.to_dict() for i in items],
            "total_rupees": total_rupees,
            "matched_count": matched_count,
        }
    )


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

    if payload.get("simulate_spot_check"):
        sim_bright = bool(payload.get("simulate_bright", expected_state != "closed"))
        val = 165 if sim_bright else 14
        frame = np.full((240, 320, 3), val, dtype=np.uint8)
        cv2.putText(frame, f"SOP: {check_name}", (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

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
    pass_rate = round((passed / len(checks)) * 100.0, 1) if checks else 100.0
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
        uptime_pct = round((online / len(cams)) * 100.0, 1) if cams else 100.0

        checks = SpotCheck.query.filter_by(organization_id=org_id, site_id=s.id).all()
        passed = sum(1 for ch in checks if ch.status == "pass")
        sop_pct = round((passed / len(checks)) * 100.0, 1) if checks else 100.0

        pos_items = PosException.query.filter_by(organization_id=org_id, site_id=s.id).all()
        pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)

        score = max(0, min(100, round(0.4 * uptime_pct + 0.6 * sop_pct - min(30.0, pos_rupees / 100.0), 1)))
        ranked.append(
            {
                "site_id": s.id,
                "site_name": s.name,
                "address": s.address or "",
                "cameras_count": len(cams),
                "uptime_pct": uptime_pct,
                "sop_pass_pct": sop_pct,
                "pos_exceptions_rupees": pos_rupees,
                "overall_score": score,
            }
        )

    ranked.sort(key=lambda x: x["overall_score"], reverse=True)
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
