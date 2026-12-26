"""Phase 2: Multi-tenant Daily Owner Report, Money-Leakage Score, 60s Highlights Reel, and SHA-256 Evidence Pack."""

from datetime import datetime, timedelta, timezone
import csv
import io
from typing import Any, Optional

from flask import Blueprint, Response, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import csv_safe
from backend.app.validation import id_arg, int_arg
from backend.app.validation import parse_id
from backend.app.extensions import db
from backend.app.frames import frame_from_request
from backend.app.models import AuditLog, Camera, CustomRule, Event, Organization, PosException, SpotCheck
from edge_core.anomaly import detect_baseline_anomalies
from edge_core.copilot import answer_shop_question
from edge_core.crypto import decrypt_secret
from edge_core.evidence import build_evidence_pack_zip, build_highlights_reel_mp4
from edge_core.fire_smoke import analyse_frame_for_fire_smoke
from edge_core.forecast import forecast_footfall
from edge_core.heatmap import build_heatmap
from edge_core.path_tracker import build_anonymized_visitor_paths
from edge_core.placement import analyze_camera_placement
from edge_core.semantic_search import semantic_rank_events
from edge_core.stream import grab_snapshot
from edge_core.voice_note import build_shift_handover_script

reports_bp = Blueprint("reports", __name__, url_prefix="/api")

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _read_storage_bytes(storage: Any, key: Optional[str]) -> Optional[bytes]:
    if not key:
        return None
    try:
        if storage.exists(key):
            return storage.read_media(key, current_app.config.get("FERNET_KEY", ""))
    except Exception:
        return None
    return None


@reports_bp.get("/reports/daily")
@jwt_required()
def daily_owner_report():
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    cutoff = _utcnow() - timedelta(hours=24)

    cameras = Camera.query.filter_by(organization_id=org_id).all()
    events = (
        Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= cutoff)
        .order_by(Event.occurred_at.desc())
        .all()
    )

    online = sum(1 for c in cameras if c.status == "online")
    offline = sum(1 for c in cameras if c.status != "online")
    valid_events = [e for e in events if e.feedback != "down"]

    recommendations: list[str] = []
    if offline > 0:
        recommendations.append(f"{offline} camera(s) are offline—check edge agent heartbeat, power, or LAN.")
    high_count = sum(1 for e in valid_events if e.severity == "high")
    if high_count > 0:
        recommendations.append(f"Review {high_count} high-severity event(s) in the Events timeline.")
    if not cameras:
        recommendations.append("No cameras added yet. Add one to start getting reports.")
    elif not recommendations:
        recommendations.append(f"All {len(cameras)} camera(s) are online and no high-severity incidents were flagged today.")

    return jsonify(
        {
            "report": {
                "organization_name": org.name if org else "Organization",
                "business_type": org.business_type if org else "retail",
                "generated_at": _utcnow().isoformat() + "Z",
                "camera_summary": {"total": len(cameras), "online": online, "offline": offline},
                "event_summary": {
                    "total_24h": len(events),
                    "high_severity": high_count,
                },
                "recommendations": recommendations,
                "top_events": [e.to_dict() for e in events[:5]],
            }
        }
    )


@reports_bp.get("/reports/leakage-score")
@jwt_required()
def leakage_score():
    org_id = _org_id()
    cutoff = _utcnow() - timedelta(hours=24)
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= cutoff).all()
    valid = [e for e in events if e.feedback != "down"]

    # Counts only. Rupee figures come solely from imported POS exceptions (real billing data).
    causes: dict[str, dict[str, Any]] = {}
    for e in valid:
        if e.type not in causes:
            causes[e.type] = {"cause": e.type.replace("_", " ").title(), "count": 0}
        causes[e.type]["count"] += 1
    top_causes = sorted(causes.values(), key=lambda x: x["count"], reverse=True)[:3]

    pos_items = PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= cutoff).all()
    pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)

    return jsonify({
        "events_24h": len(valid),
        "top_causes": top_causes,
        "pos_exceptions_count": len(pos_items),
        "pos_exceptions_rupees": pos_rupees,
    })


@reports_bp.get("/reports/highlights-reel")
@jwt_required()
def highlights_reel():
    org_id = _org_id()
    cutoff = _utcnow() - timedelta(hours=24)
    events = (
        Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= cutoff)
        .order_by(Event.occurred_at.desc())
        .limit(15)
        .all()
    )
    storage = current_app.config["STORAGE"]
    items = [(e.to_dict(), _read_storage_bytes(storage, e.snapshot_path)) for e in events]
    mp4_bytes = build_highlights_reel_mp4(items)
    return Response(
        mp4_bytes,
        mimetype="video/mp4",
        headers={"Content-Disposition": "attachment; filename=camtrack_highlights_reel.mp4"},
    )


@reports_bp.get("/events/<int:event_id>/evidence-pack")
@jwt_required()
def evidence_pack(event_id: int):
    org_id = _org_id()
    evt = Event.query.filter_by(id=event_id, organization_id=org_id).first()
    if not evt:
        return jsonify({"error": "Event not found"}), 404

    storage = current_app.config["STORAGE"]
    snap_bytes = _read_storage_bytes(storage, evt.snapshot_path)
    clip_bytes = _read_storage_bytes(storage, evt.clip_path)

    zip_bytes, manifest_sha = build_evidence_pack_zip(
        evt.to_dict(),
        snapshot_bytes=snap_bytes,
        clip_bytes=clip_bytes,
        exported_by=f"user:{get_jwt_identity()}",
    )

    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="EXPORT_EVIDENCE_PACK",
            detail=f"Exported SHA-256 evidence pack for event #{evt.id} ({manifest_sha[:12]}...)",
        )
    )
    db.session.commit()

    return Response(
        zip_bytes,
        mimetype="application/zip",
        headers={"Content-Disposition": f"attachment; filename=evidence_event_{event_id}.zip"},
    )


@reports_bp.post("/copilot/ask")
@jwt_required()
def copilot_ask():
    """Phase 3: Multi-tenant Ask Your Shop copilot over verified event store."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    use_ollama = bool(payload.get("use_ollama", False))

    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(100).all()
    res = answer_shop_question(question=question, events=[e.to_dict() for e in events], use_ollama=use_ollama)
    return jsonify(res)


@reports_bp.get("/learning/precision")
@jwt_required()
def learning_precision():
    """Phase 3: Per-site alert precision % and threshold tuning guidance from 👍/👎 feedback."""
    org_id = _org_id()
    events = Event.query.filter_by(organization_id=org_id).all()
    rated = [e for e in events if e.feedback in ("up", "down")]
    up_count = sum(1 for e in rated if e.feedback == "up")
    down_count = sum(1 for e in rated if e.feedback == "down")
    precision_pct = round((up_count / len(rated)) * 100.0, 1) if rated else None

    if len(rated) >= 3 and precision_pct is not None and precision_pct < 70.0:
        tuning = "Raise confidence threshold (+0.10) to reduce false alarms"
    elif len(rated) >= 3:
        tuning = "Thresholds well-calibrated for this site"
    else:
        tuning = "Rate at least 3 events 👍/👎 to unlock automatic threshold tuning"

    return jsonify(
        {
            "total_events": len(events),
            "rated_events": len(rated),
            "useful": up_count,
            "false_alarms": down_count,
            "precision_pct": precision_pct,
            "tuning_recommendation": tuning,
        }
    )


@reports_bp.get("/reports/summary")
@jwt_required()
def multi_level_summary():
    """Phase 8: Peak Shift (8h), Daily (24h), or Weekly (7d) executive summary with CSV export."""
    org_id = _org_id()
    period = (request.args.get("period") or "daily").lower()
    lang = (request.args.get("lang") or "en").strip().lower()
    if lang not in ("en", "ta", "hi"):
        lang = "en"
    fmt = (request.args.get("format") or "json").lower()

    hours_map = {"shift": 8, "daily": 24, "weekly": 168}
    hours = hours_map.get(period, 24)
    now = _utcnow()
    cur_start = now - timedelta(hours=hours)
    prev_start = cur_start - timedelta(hours=hours)

    cur_events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= cur_start).all()
    prev_events = Event.query.filter(
        Event.organization_id == org_id,
        Event.occurred_at >= prev_start,
        Event.occurred_at < cur_start,
    ).all()

    valid_cur = [e for e in cur_events if e.feedback != "down"]
    high_cur = sum(1 for e in valid_cur if e.severity == "high")
    delta_events = len(cur_events) - len(prev_events)

    sop_checks = SpotCheck.query.filter(SpotCheck.organization_id == org_id, SpotCheck.checked_at >= cur_start).all()
    # No spot checks -> no compliance figure (never report 100% for "no data").
    sop_pass_pct = round((sum(1 for s in sop_checks if s.status == "pass") / len(sop_checks)) * 100.0, 1) if sop_checks else None

    pos_rupees = round(
        sum(
            p.amount_rupees
            for p in PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= cur_start).all()
        ),
        2,
    )
    active_rules = CustomRule.query.filter_by(organization_id=org_id, enabled=True).count()
    org = db.session.get(Organization, org_id)

    org_name = org.name if org else "Business"
    if lang == "ta":
        narrative = (
            f"{org_name} ({period} சுருக்கம்): {len(cur_events)} நிகழ்வுகள் "
            f"({high_cur} அதிக தீவிரம்), POS விதிவிலக்குகள் ₹{pos_rupees}."
        )
    elif lang == "hi":
        narrative = (
            f"{org_name} ({period} सारांश): {len(cur_events)} घटनाएं "
            f"({high_cur} उच्च गंभीरता), POS अपवाद ₹{pos_rupees}."
        )
    else:
        narrative = (
            f"{org_name} ({period.title()} Summary): "
            f"{len(cur_events)} events ({'+' if delta_events >= 0 else ''}{delta_events} vs prior {period}), "
            f"{high_cur} high-severity, "
            f"SOP compliance {f'{sop_pass_pct}%' if sop_pass_pct is not None else 'not measured (no spot checks)'}, "
            f"POS exceptions ₹{pos_rupees}."
        )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Event ID", "Camera", "Type", "Severity", "Occurred At", "Feedback"])
        for e in cur_events:
            writer.writerow(csv_safe.row([e.id, e.camera.name if e.camera else e.camera_id, e.type, e.severity,
                                          e.occurred_at.isoformat(), e.feedback or ""]))
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename=camtrack_{period}_summary.csv"},
        )

    return jsonify(
        {
            "period": period,
            "language": lang,
            "hours": hours,
            "narrative": narrative,
            "metrics": {
                "total_events": len(cur_events),
                "delta_vs_prior": delta_events,
                "high_severity": high_cur,
                "sop_pass_pct": sop_pass_pct,
                "pos_exceptions_rupees": pos_rupees,
                "active_custom_rules": active_rules,
            },
        }
    )


@reports_bp.post("/cameras/<int:camera_id>/placement-coach")
@jwt_required()
def camera_placement_coach(camera_id: int):
    """Evaluate camera mounting, lighting, glare, and sharpness from a real frame."""

    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    frame, err = frame_from_request(cam, payload)
    if err:
        return err

    return jsonify(analyze_camera_placement(frame))


# ── Fire & Smoke Detection ─────────────────────────────────────────────────────

@reports_bp.post("/cameras/<int:cam_id>/fire-smoke")
@jwt_required()
def fire_smoke_check(cam_id: int):
    """
    Analyse a base64 frame or live RTSP snapshot for fire/smoke.

    Body (JSON): { "frame_b64": "<base64 PNG/JPEG>" }  — OR omit to use live RTSP grab.
    """
    import base64
    import numpy as np

    org_id = int(get_jwt()["org_id"])
    cam = Camera.query.filter_by(id=cam_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    frame_b64 = payload.get("frame_b64", "")

    if frame_b64:
        import cv2
        raw = base64.b64decode(frame_b64)
        arr = np.frombuffer(raw, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    result = analyse_frame_for_fire_smoke(frame)

    # Auto-create a critical event if fire detected
    if result["alert_level"] == "critical":
        ev = Event(
            organization_id=org_id,
            camera_id=cam_id,
            type="fire_detected",
            severity="high",
            meta_json={
                "confidence": result["confidence"],
                "description": f"FIRE detected! Confidence: {result['confidence']:.1%}",
                "method": result.get("method"),
            },
        )
        db.session.add(ev)
        db.session.commit()
        result["event_id"] = ev.id

    return jsonify(result)


# ── Footfall Forecast ──────────────────────────────────────────────────────────

@reports_bp.get("/reports/forecast")
@jwt_required()
def footfall_forecast():
    """
    Forecast footfall for a site for the next N days.

    Query params: site_id=<int>, days=7 (default)
    """
    org_id = int(get_jwt()["org_id"])
    site_id = id_arg("site_id")
    days = int_arg("days", 7, 1, 30)

    # Gather historical daily event counts (last 90 days)
    since = _utcnow() - timedelta(days=90)
    query = db.session.execute(
        db.text("""
            SELECT DATE(e.occurred_at) as day, COUNT(*) as cnt
            FROM events e
            JOIN cameras c ON c.id = e.camera_id
            WHERE e.organization_id = :org AND e.occurred_at >= :since
              AND (:site IS NULL OR c.site_id = :site)
            GROUP BY DATE(e.occurred_at)
            ORDER BY day
        """),
        {"org": org_id, "since": since.isoformat(), "site": site_id},
    )
    rows = query.fetchall()
    dates = [str(r[0]) for r in rows]
    counts = [float(r[1]) for r in rows]

    forecast = forecast_footfall(counts, dates, n_days=days)
    forecast["site_id"] = site_id
    forecast["history_days"] = len(counts)
    return jsonify(forecast)


# ── Crowd Heat Map ─────────────────────────────────────────────────────────────

@reports_bp.post("/reports/heatmap")
@jwt_required()
def crowd_heatmap():
    """
    Build a crowd density heat map from recent detections stored as events.

    Body (JSON):
        {
          "site_id": <int>,       # optional — scope to site
          "hours": 8,             # look-back window (default 8h)
          "frame_width": 1280,
          "frame_height": 720
        }
    """
    org_id = int(get_jwt()["org_id"])
    payload = request.get_json(silent=True) or {}
    site_id = payload.get("site_id")
    hours = int(payload.get("hours", 8))
    fw = int(payload.get("frame_width", 1280))
    fh = int(payload.get("frame_height", 720))

    since = _utcnow() - timedelta(hours=hours)
    query = db.session.execute(
        db.text("""
            SELECT e.meta_json
            FROM events e
            JOIN cameras c ON c.id = e.camera_id
            WHERE e.organization_id = :org AND e.occurred_at >= :since
              AND (:site IS NULL OR c.site_id = :site)
            LIMIT 2000
        """),
        {"org": org_id, "since": since.isoformat(), "site": site_id},
    )
    rows = query.fetchall()

    import json
    detections = []
    for (meta_json,) in rows:
        try:
            meta = json.loads(meta_json or "{}")
            bbox = meta.get("bbox") or {}
            if bbox:
                x1, y1, x2, y2 = bbox.get("x1", 0), bbox.get("y1", 0), bbox.get("x2", fw), bbox.get("y2", fh)
                detections.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2})
            elif "cx" in meta:
                detections.append({"cx": meta["cx"], "cy": meta["cy"]})
        except Exception:
            pass

    result = build_heatmap(detections, frame_width=fw, frame_height=fh)
    result["site_id"] = site_id
    result["hours"] = hours
    return jsonify(result)


# ── Baseline-Week Anomaly Detection ────────────────────────────────────────────

@reports_bp.get("/reports/anomaly")
@jwt_required()
def baseline_anomaly_report():
    """Compare last 24h hourly event counts against the prior 7-day baseline (org-wide or per-camera)."""
    org_id = int(get_jwt()["org_id"])
    org = db.session.get(Organization, org_id)
    now = _utcnow()
    week_ago = now - timedelta(days=8)
    day_ago = now - timedelta(hours=24)

    raw_cam = request.args.get("camera_id")
    query = Event.query.filter(
        Event.organization_id == org_id,
        Event.occurred_at >= week_ago,
    )
    cam_id = None
    if raw_cam is not None and raw_cam != "":
        try:
            cam_id = parse_id(raw_cam)
        except (TypeError, ValueError):
            return jsonify({"error": "Valid camera_id required"}), 400
        Camera.query.filter_by(id=cam_id, organization_id=org_id).first_or_404()
        query = query.filter(Event.camera_id == cam_id)

    events = query.all()

    baseline_buckets: dict[tuple[int, str], int] = {}
    current_hourly: dict[int, float] = {h: 0.0 for h in range(24)}

    for ev in events:
        hr = ev.occurred_at.hour
        if ev.occurred_at >= day_ago:
            current_hourly[hr] = current_hourly.get(hr, 0.0) + 1.0
        else:
            day_key = ev.occurred_at.strftime("%Y-%m-%d")
            baseline_buckets[(hr, day_key)] = baseline_buckets.get((hr, day_key), 0) + 1

    baseline_hourly: dict[int, list[float]] = {h: [] for h in range(24)}
    for (hr, _day), cnt in baseline_buckets.items():
        baseline_hourly[hr].append(float(cnt))

    quiet = None
    if org and org.quiet_hours_start is not None and org.quiet_hours_end is not None:
        quiet = (org.quiet_hours_start, org.quiet_hours_end)

    report = detect_baseline_anomalies(baseline_hourly, current_hourly, quiet_hours=quiet)
    report["organization_id"] = org_id
    if cam_id is not None:
        report["camera_id"] = cam_id
    return jsonify(report)


# ── Shift Handover Voice Note (EN / TA / HI) ──────────────────────────────────

@reports_bp.get("/reports/voice-note")
@jwt_required()
def shift_voice_note():
    """Return a localized (EN/TA/HI) shift handover script or playable WAV audio."""
    org_id = int(get_jwt()["org_id"])
    lang = (request.args.get("lang") or "en").strip().lower()
    fmt = (request.args.get("format") or "json").strip().lower()

    org = db.session.get(Organization, org_id)
    cams = Camera.query.filter_by(organization_id=org_id).all()
    since = _utcnow() - timedelta(hours=12)
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()

    high = sum(1 for e in events if e.severity == "high")
    online = sum(1 for c in cams if c.status == "online")

    note = build_shift_handover_script(
        org_name=org.name if org else "CamTrack Store",
        total_events=len(events),
        high_severity=high,
        cameras_online=online,
        cameras_total=len(cams),
        lang=lang,
    )

    if fmt == "wav":
        return jsonify({"error": "Spoken audio is not available yet: no text-to-speech engine is installed. "
                                 "Use the text note instead.", "reason_code": "TTS_NOT_AVAILABLE"}), 501
    return jsonify(note)


# ── Multi-Sample Accuracy Benchmark & Per-Site Auto-Tuner ──────────────────────

@reports_bp.post("/reports/learning/auto-tune")
@jwt_required()
def auto_tune_thresholds():
    """Compute recommended confidence threshold from site 👍/👎 feedback and persist as a CustomRule."""
    org_id = int(get_jwt()["org_id"])
    events = Event.query.filter_by(organization_id=org_id).all()
    up = sum(1 for e in events if e.feedback in ("up", "true_positive"))
    down = sum(1 for e in events if e.feedback in ("down", "false_alarm"))
    total_rated = up + down

    base_conf = 0.50
    if total_rated >= 3:
        fp_rate = down / total_rated
        if fp_rate > 0.30:
            new_conf = min(0.85, round(base_conf + 0.15, 2))
            action = "raised_threshold_to_reduce_false_alarms"
        elif fp_rate < 0.10:
            new_conf = max(0.35, round(base_conf - 0.05, 2))
            action = "lowered_threshold_for_higher_recall"
        else:
            new_conf = base_conf
            action = "kept_balanced_threshold"
    else:
        new_conf = base_conf
        action = "insufficient_feedback_using_default"

    rule = CustomRule.query.filter_by(organization_id=org_id, name="Auto-Tuned Detection Confidence").first()
    if not rule:
        rule = CustomRule(
            organization_id=org_id,
            name="Auto-Tuned Detection Confidence",
            kpi_label=f"conf={new_conf}",
            trigger_type="motion",
            severity="low",
            rupee_impact=0,
            enabled=True,
        )
        db.session.add(rule)
    else:
        rule.kpi_label = f"conf={new_conf}"

    db.session.add(AuditLog(
        organization_id=org_id,
        action="AUTO_TUNE_CONFIDENCE",
        detail=f"Auto-tuned confidence to {new_conf} ({action}, up={up}, down={down})",
    ))
    db.session.commit()

    return jsonify({
        "recommended_confidence": new_conf,
        "action": action,
        "rated_up": up,
        "rated_down": down,
        "total_rated": total_rated,
    })


# ── Multi-Camera Synchronized Incident Replay (Solink parity) ──────────────────

@reports_bp.get("/events/<int:event_id>/sync-replay")
@jwt_required()
def multi_cam_sync_replay(event_id: int):
    """Return synchronized views across all cameras in the same site around an event timestamp."""
    org_id = int(get_jwt()["org_id"])
    anchor = Event.query.filter_by(id=event_id, organization_id=org_id).first()
    if not anchor:
        return jsonify({"error": "Event not found"}), 404

    window_sec = min(600, max(10, int(request.args.get("window_seconds", 120))))
    anchor_cam = db.session.get(Camera, anchor.camera_id)
    site_id = anchor_cam.site_id if anchor_cam else None

    t_start = anchor.occurred_at - timedelta(seconds=window_sec)
    t_end = anchor.occurred_at + timedelta(seconds=window_sec)

    site_cams = (
        Camera.query.filter_by(organization_id=org_id, site_id=site_id).all()
        if site_id is not None
        else Camera.query.filter_by(organization_id=org_id).all()
    )

    streams = []
    for cam in site_cams:
        nearby = (
            Event.query.filter(
                Event.organization_id == org_id,
                Event.camera_id == cam.id,
                Event.occurred_at >= t_start,
                Event.occurred_at <= t_end,
            )
            .order_by(Event.occurred_at.asc())
            .all()
        )
        streams.append({
            "camera_id": cam.id,
            "camera_name": cam.name,
            "is_anchor": cam.id == anchor.camera_id,
            "events": [e.to_dict() for e in nearby],
            "snapshot_url": f"/api/cameras/{cam.id}/snapshot",
        })

    return jsonify({
        "anchor_event": anchor.to_dict(),
        "site_id": site_id,
        "window_seconds": window_sec,
        "camera_streams": streams,
    })


# ── Semantic Vector Event Search (Coram AI / Ambient.ai parity) ───────────────

@reports_bp.post("/copilot/semantic-search")
@jwt_required()
def semantic_event_search():
    """Rank org events by TF-IDF + synonym cosine similarity against a natural-language query."""
    org_id = int(get_jwt()["org_id"])
    payload = request.get_json(silent=True) or {}
    query = (payload.get("query") or "").strip()
    top_k = min(25, max(1, int(payload.get("top_k") or 10)))
    if not query:
        return jsonify({"error": "query is required"}), 400

    events = (
        Event.query.filter_by(organization_id=org_id)
        .order_by(Event.occurred_at.desc())
        .limit(300)
        .all()
    )
    event_dicts = [e.to_dict() for e in events]
    ranked = semantic_rank_events(query, event_dicts, top_k=top_k)
    return jsonify({
        "query": query,
        "searched_count": len(event_dicts),
        "results": ranked,
    })


# ── Multi-Camera Anonymized Visitor Path Tracking ──────────────────────────────

@reports_bp.get("/reports/visitor-paths")
@jwt_required()
def anonymized_visitor_paths():
    """Return anonymized cross-camera visitor paths and top transitions for a site."""
    org_id = int(get_jwt()["org_id"])
    site_id = id_arg("site_id")
    hours = int_arg("hours", 24, 1, 168)
    since = _utcnow() - timedelta(hours=hours)

    q = (
        Event.query.join(Camera, Camera.id == Event.camera_id)
        .filter(Event.organization_id == org_id, Event.occurred_at >= since)
    )
    if site_id is not None:
        q = q.filter(Camera.site_id == site_id)
    rows = q.order_by(Event.occurred_at.asc()).limit(1000).all()

    event_dicts = [
        {
            **e.to_dict(),
            "occurred_dt": e.occurred_at,
        }
        for e in rows
    ]
    report = build_anonymized_visitor_paths(event_dicts)
    report["site_id"] = site_id
    report["hours"] = hours
    return jsonify(report)
