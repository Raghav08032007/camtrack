"""Phase 4: Multi-tenant Vertical AI Packs (Retail Queue, Factory PPE, Warehouse ALPR, ONVIF)."""

import base64
from datetime import datetime, timezone
import uuid

import cv2
import numpy as np
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, Event, Organization, PosException, Zone
from edge_core.analytics import analyze_queue_and_walkaways, generate_simulated_queue_frames
from edge_core.audio_events import analyze_audio_samples, analyze_wav_bytes
from edge_core.crypto import decrypt_secret
from edge_core.custom_watcher import evaluate_watch_prompt
from edge_core.deterrence import trigger_deterrence_action
from edge_core.energy import analyze_energy_waste
from edge_core.fall_detection import analyse_fall_from_boxes, analyse_frame_for_fall
from edge_core.hospitality import analyze_rider_handover, check_kitchen_hygiene
from edge_core.ocr_alpr import detect_plate_regions, generate_sample_plate_image
from edge_core.onvif_discovery import discover_onvif_cameras
from edge_core.privacy import blur_faces
from edge_core.restaurant_ops import (
    analyze_table_turnaround,
    build_restaurant_summary_card,
    check_cold_storage_door,
    check_waste_zone,
    evaluate_rush_hour_staffing,
)
from edge_core.retail_ops import (
    analyze_aisle_dwell,
    check_jewellery_security,
    check_pharmacy_restricted_cabinet,
    check_store_opening_sla,
    format_retail_whatsapp_pnl_card,
    verify_vendor_delivery,
)
from edge_core.retail_vision import detect_concealment_gesture, detect_shelf_gaps
from edge_core.safety import evaluate_safety_ppe, generate_simulated_safety_frame
from edge_core.stream import encode_jpeg, grab_snapshot
from edge_core.verticals import VERTICAL_PACKS, get_vertical_pack

vertical_bp = Blueprint("verticals", __name__, url_prefix="/api")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@vertical_bp.post("/cameras/<int:camera_id>/queue-check")
@jwt_required()
def queue_walkaway_check(camera_id: int):
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    org = db.session.get(Organization, org_id)

    if payload.get("simulate_queue"):
        frames = generate_simulated_queue_frames()
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frames = []
        for _ in range(3):
            fr, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
            if not res.success or fr is None:
                return jsonify(res.to_dict()), 502
            frames.append(fr)

    queue_zone = Zone.query.filter_by(camera_id=cam.id, organization_id=org_id, type="count").first()
    queue_poly = queue_zone.polygon_json if queue_zone else None

    result = analyze_queue_and_walkaways(
        frames=frames,
        queue_polygon=queue_poly,
        avg_ticket_rupees=int(payload.get("avg_ticket_rupees") or 250),
    )

    annotated = result["annotated_frame"]
    faces_blurred = 0
    if org and org.privacy_blur_default:
        annotated, faces_blurred = blur_faces(annotated)

    storage = current_app.config["STORAGE"]
    snap_path = storage.save_bytes(
        f"org_{org_id}/snapshots/{uuid.uuid4().hex}.jpg",
        encode_jpeg(annotated, quality=85),
    )

    walkaways = result["walkaway_count"]
    lost_rs = result["estimated_lost_rupees"]
    evt = Event(
        organization_id=org_id,
        camera_id=cam.id,
        type="queue_walkaway" if walkaways > 0 else "queue_check",
        severity="high" if walkaways > 0 else "low",
        occurred_at=_utcnow(),
        snapshot_path=snap_path,
        meta_json={
            "peak_queue": result["peak_queue"],
            "current_queue": result["current_queue"],
            "walkaway_count": walkaways,
            "estimated_lost_rupees": lost_rs,
            "faces_blurred": faces_blurred,
        },
    )
    db.session.add(evt)
    db.session.commit()

    return jsonify(
        {
            "queue_metrics": {
                "peak_queue": result["peak_queue"],
                "current_queue": result["current_queue"],
                "walkaway_count": walkaways,
                "estimated_lost_rupees": lost_rs,
            },
            "event": evt.to_dict(),
        }
    ), 201


@vertical_bp.post("/cameras/<int:camera_id>/safety-check")
@jwt_required()
def safety_ppe_check(camera_id: int):
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    org = db.session.get(Organization, org_id)

    if payload.get("simulate_safety"):
        frame = generate_simulated_safety_frame(missing_ppe=bool(payload.get("missing_ppe", True)))
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    safety = evaluate_safety_ppe(frame)
    annotated = safety["annotated_frame"]
    faces_blurred = 0
    if org and org.privacy_blur_default:
        annotated, faces_blurred = blur_faces(annotated)

    storage = current_app.config["STORAGE"]
    snap_path = storage.save_bytes(
        f"org_{org_id}/snapshots/{uuid.uuid4().hex}.jpg",
        encode_jpeg(annotated, quality=85),
    )

    ppe_ok = safety["ppe_detected"]
    evt = Event(
        organization_id=org_id,
        camera_id=cam.id,
        type="safety_ok" if ppe_ok else "ppe_violation",
        severity="low" if ppe_ok else "high",
        occurred_at=_utcnow(),
        snapshot_path=snap_path,
        meta_json={
            "ppe_detected": ppe_ok,
            "hivis_coverage_pct": safety["hivis_coverage_pct"],
            "faces_blurred": faces_blurred,
        },
    )
    db.session.add(evt)
    db.session.commit()

    return jsonify(
        {
            "safety": {"ppe_detected": ppe_ok, "hivis_coverage_pct": safety["hivis_coverage_pct"]},
            "event": evt.to_dict(),
        }
    ), 201


@vertical_bp.post("/tools/alpr-ocr")
@jwt_required()
def alpr_ocr():
    payload = request.get_json(silent=True) or {}
    if payload.get("image_b64"):
        raw = payload["image_b64"].split(",")[-1]
        arr = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
    else:
        frame = generate_sample_plate_image(plate_text=(payload.get("sample_text") or "KA 01 AB 1234").strip())
    return jsonify(detect_plate_regions(frame))


@vertical_bp.post("/cameras/onvif-discover")
@jwt_required()
def onvif_discover():
    payload = request.get_json(silent=True) or {}
    timeout = min(4.0, max(0.5, float(payload.get("timeout_seconds") or 1.5)))
    devices = discover_onvif_cameras(timeout_seconds=timeout)
    return jsonify({"probe_sent": True, "timeout_seconds": timeout, "discovered": devices})


@vertical_bp.get("/verticals")
@jwt_required()
def list_vertical_packs():
    """Return all 10 per-business personalization packs and the org's active pack."""
    org = db.session.get(Organization, _org_id())
    active_key = org.business_type if org else "retail"
    return jsonify(
        {
            "active_business_type": active_key,
            "active_pack": get_vertical_pack(active_key),
            "packs": list(VERTICAL_PACKS.values()),
        }
    )


@vertical_bp.put("/verticals/apply")
@jwt_required()
def apply_vertical_pack():
    """Personalize the organization for a specific business type and optionally seed default zones."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    btype = (payload.get("business_type") or "").strip().lower()
    if btype not in VERTICAL_PACKS:
        return jsonify({"error": f"Unknown business_type '{btype}'"}), 400

    org = db.session.get(Organization, org_id)
    if org:
        org.business_type = btype

    pack = VERTICAL_PACKS[btype]
    created_zones: list[dict] = []
    cam_id = payload.get("camera_id")
    if cam_id:
        cam = Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
        if not cam:
            return jsonify({"error": "Camera not found"}), 404
        for idx, dz in enumerate(pack["default_zones"]):
            z = Zone(
                organization_id=org_id,
                camera_id=cam.id,
                name=dz["name"],
                type=dz["type"],
                polygon_json=[
                    {"x": 0.1 + idx * 0.1, "y": 0.15},
                    {"x": 0.8 - idx * 0.05, "y": 0.15},
                    {"x": 0.8 - idx * 0.05, "y": 0.85},
                    {"x": 0.1 + idx * 0.1, "y": 0.85},
                ],
                schedule_json={"always": True},
            )
            db.session.add(z)
            db.session.flush()
            created_zones.append(z.to_dict())

    db.session.add(
        AuditLog(
            organization_id=org_id,
            action="APPLY_VERTICAL_PACK",
            detail=f"Applied vertical personalization pack '{btype}'",
        )
    )
    db.session.commit()
    return jsonify({
        "business_type": btype,
        "pack": pack,
        "organization": org.to_dict() if org else None,
        "created_zones": created_zones,
    })


@vertical_bp.post("/cameras/<int:camera_id>/fall-check")
@jwt_required()
def fall_check(camera_id: int):
    """Clinic / eldercare fall detection from bounding boxes or live/simulated frame."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    if isinstance(payload.get("boxes"), list):
        result = analyse_fall_from_boxes(payload["boxes"])
    elif payload.get("simulate_fall"):
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        cv2.rectangle(frame, (120, 220), (420, 300), (220, 220, 220), -1)  # wide horizontal person
        result = analyse_frame_for_fall(frame)
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502
        result = analyse_frame_for_fall(frame)

    if result["fall_detected"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="fall_detected",
            severity="high",
            meta_json=result,
        )
        db.session.add(evt)
        db.session.commit()
        result["event_id"] = evt.id
    return jsonify(result)


@vertical_bp.post("/cameras/<int:camera_id>/kitchen-check")
@jwt_required()
def kitchen_and_rider_check(camera_id: int):
    """Restaurant / cloud-kitchen rider handover wait-time & kitchen hygiene SOP check."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    waits = [float(x) for x in (payload.get("rider_wait_seconds") or [95, 140, 215])]
    sla = float(payload.get("sla_seconds") or 180.0)
    rider_stats = analyze_rider_handover(waits, sla_seconds=sla)

    if payload.get("simulate_kitchen"):
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        cv2.rectangle(frame, (200, 100), (320, 180), (220, 140, 20), -1)  # blue hygiene cap/gloves
    elif payload.get("image_b64"):
        raw = payload["image_b64"].split(",")[-1]
        arr = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    hygiene = check_kitchen_hygiene(frame)
    return jsonify({"camera_id": cam.id, "rider_handover": rider_stats, "kitchen_hygiene": hygiene})


@vertical_bp.post("/cameras/<int:camera_id>/energy-check")
@jwt_required()
def energy_waste_check(camera_id: int):
    """Detect lights/AC left on in empty zones and estimate wasted ₹/hr."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    people_count = int(payload.get("people_count", 0))
    hours_idle = float(payload.get("hours_idle", 1.0))

    if payload.get("simulate_waste"):
        frame = np.full((360, 640, 3), 210, dtype=np.uint8)  # bright empty room
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    result = analyze_energy_waste(frame, people_count=people_count, hours_idle=hours_idle)
    if result["energy_waste_detected"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="energy_waste",
            severity="low",
            meta_json=result,
        )
        db.session.add(evt)
        db.session.commit()
        result["event_id"] = evt.id
    return jsonify(result)


@vertical_bp.post("/cameras/<int:camera_id>/watch-prompt")
@jwt_required()
def watch_prompt_check(camera_id: int):
    """Spot-AI parity: evaluate a plain-language custom detection prompt against detections."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    prompt = (payload.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt is required"}), 400

    detections = payload.get("detections") or []
    context = payload.get("context") or {}
    res = evaluate_watch_prompt(prompt, detections, context=context)

    if res["triggered"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="custom_prompt_alert",
            severity="medium",
            meta_json=res,
        )
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/tools/alpr-watchlist")
@jwt_required()
def alpr_watchlist_check():
    """Flock-Safety parity: match detected license plates against an org watchlist/hotlist."""
    payload = request.get_json(silent=True) or {}
    detected_plate = (payload.get("plate") or "").upper().replace(" ", "").strip()
    watchlist = [str(p).upper().replace(" ", "").strip() for p in (payload.get("watchlist") or [])]

    if not detected_plate:
        return jsonify({"error": "plate is required"}), 400

    exact_match = detected_plate in watchlist
    fuzzy_matches = []
    if not exact_match:
        for wp in watchlist:
            if len(wp) == len(detected_plate):
                diffs = sum(1 for a, b in zip(wp, detected_plate) if a != b)
                if diffs <= 1:
                    fuzzy_matches.append(wp)

    matched = exact_match or len(fuzzy_matches) > 0
    return jsonify({
        "plate": detected_plate,
        "matched": matched,
        "match_type": "exact" if exact_match else ("fuzzy_1char" if fuzzy_matches else "none"),
        "matched_plates": [detected_plate] if exact_match else fuzzy_matches,
        "severity": "high" if matched else "low",
    })


@vertical_bp.post("/cameras/<int:camera_id>/deterrence")
@jwt_required()
def camera_active_deterrence(camera_id: int):
    """Spot-AI / Verkada parity: trigger siren, strobe, or speaker talk-down on a camera."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    try:
        res = trigger_deterrence_action(
            camera_name=cam.name,
            action=payload.get("action", "siren"),
            message=payload.get("message") or "Warning: You are being recorded.",
            webhook_url=(payload.get("webhook_url") or "").strip(),
            duration_seconds=int(payload.get("duration_seconds") or 10),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    evt = Event(
        organization_id=org_id,
        camera_id=cam.id,
        type="active_deterrence",
        severity="medium",
        meta_json=res,
    )
    db.session.add(evt)
    db.session.add(AuditLog(
        organization_id=org_id,
        action="ACTIVE_DETERRENCE",
        detail=f"Triggered {res['action']} on camera '{cam.name}' ({res['delivery_mode']})",
    ))
    db.session.commit()
    res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/audio-check")
@jwt_required()
def camera_audio_check(camera_id: int):
    """Analyse WAV audio (base64) or simulated tone for glass_break, alarm_siren, or scream_shout."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    if payload.get("wav_b64"):
        raw = base64.b64decode(payload["wav_b64"].split(",")[-1])
        res = analyze_wav_bytes(raw)
    elif payload.get("simulate_type"):
        sim = payload["simulate_type"].strip().lower()
        sr = 16000
        t = np.linspace(0, 0.5, int(sr * 0.5), endpoint=False)
        if sim == "glass_break":
            rng = np.random.default_rng(42)
            sig = 0.6 * np.sin(2 * np.pi * 5200 * t) + 0.4 * rng.normal(0, 0.5, len(t))
        elif sim == "alarm_siren":
            sig = 0.7 * np.sin(2 * np.pi * 1500 * t)
        elif sim == "scream_shout":
            sig = 0.45 * np.sin(2 * np.pi * 600 * t) + 0.35 * np.sin(2 * np.pi * 950 * t)
        else:
            sig = 0.01 * np.sin(2 * np.pi * 200 * t)
        res = analyze_audio_samples(sig, sample_rate=sr)
    else:
        return jsonify({"error": "Provide wav_b64 or simulate_type"}), 400

    if res["detected"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type=f"audio_{res['event_type']}",
            severity="high",
            meta_json=res,
        )
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/concealment-check")
@jwt_required()
def concealment_check(camera_id: int):
    """Veesion parity: evaluate anonymized hand-to-bag/pocket concealment motion."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    seq = payload.get("pose_sequence")
    if seq is None and payload.get("simulate_concealment"):
        seq = [
            {"hand_x": 0.25, "hand_y": 0.40, "bag_or_pocket_x": 0.50, "bag_or_pocket_y": 0.55},
            {"hand_x": 0.48, "hand_y": 0.53, "bag_or_pocket_x": 0.50, "bag_or_pocket_y": 0.55},
        ]
    elif seq is None:
        return jsonify({"error": "Provide pose_sequence or simulate_concealment=true"}), 400

    res = detect_concealment_gesture(seq)
    if res["concealment_detected"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="concealment_suspect",
            severity="high",
            meta_json=res,
        )
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/shelf-gap")
@jwt_required()
def shelf_gap_check(camera_id: int):
    """Detect empty retail shelf slots needing restock from snapshot or simulated shelf."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    if payload.get("simulate_empty_shelf"):
        # Left half stocked with textured boxes, right half blank/empty
        frame = np.full((240, 400, 3), 210, dtype=np.uint8)
        for y in range(20, 220, 25):
            for x in range(10, 180, 25):
                cv2.rectangle(frame, (x, y), (x + 18, y + 18), (40, 80, 160), 2)
    elif payload.get("image_b64"):
        raw = payload["image_b64"].split(",")[-1]
        arr = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    result = detect_shelf_gaps(frame)
    if result["restock_needed"]:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="shelf_restock_needed",
            severity="low",
            meta_json=result,
        )
        db.session.add(evt)
        db.session.commit()
        result["event_id"] = evt.id
    return jsonify(result)


@vertical_bp.post("/fleet/telematics")
@jwt_required()
def fleet_dashcam_safety():
    """Samsara parity: evaluate delivery/fleet dashcam telematics (speed, harsh braking, distraction)."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    vehicle_id = (payload.get("vehicle_id") or "").strip()
    if not vehicle_id:
        return jsonify({"error": "vehicle_id is required"}), 400

    speed_kmh = float(payload.get("speed_kmh") or 0.0)
    speed_limit = float(payload.get("speed_limit_kmh") or 80.0)
    harsh_brake_g = float(payload.get("harsh_brake_g") or 0.0)
    distracted = bool(payload.get("distracted_driver", False))

    violations = []
    if speed_kmh > speed_limit:
        violations.append("overspeed")
    if harsh_brake_g >= 0.45:
        violations.append("harsh_braking")
    if distracted:
        violations.append("distracted_driving")

    safety_score = max(0, 100 - len(violations) * 25)
    cam = Camera.query.filter_by(organization_id=org_id).first()
    event_id = None
    if violations and cam:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="fleet_safety_alert",
            severity="high" if len(violations) >= 2 or distracted else "medium",
            meta_json={"vehicle_id": vehicle_id, "violations": violations, "speed_kmh": speed_kmh},
        )
        db.session.add(evt)
        db.session.commit()
        event_id = evt.id

    return jsonify({
        "vehicle_id": vehicle_id,
        "violations": violations,
        "safety_score": safety_score,
        "event_id": event_id,
    })


@vertical_bp.get("/retail/command-center")
@jwt_required()
def retail_command_center():
    """Unified Retail Owner Cockpit: leakage ₹, POS exceptions, walk-aways, concealment & restock alerts."""
    from datetime import timedelta
    org_id = _org_id()
    since = _utcnow() - timedelta(hours=24)

    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()
    pos_items = PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= since).all()

    walkaways = sum(1 for e in events if e.type == "queue_walkaway")
    concealments = sum(1 for e in events if e.type == "concealment_suspect")
    restocks = sum(1 for e in events if e.type == "shelf_restock_needed")
    pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)
    walkaway_rupees = walkaways * 250
    total_leak_rupees = round(pos_rupees + walkaway_rupees + concealments * 450, 2)
    leakage_score = min(100, int(walkaways * 12 + concealments * 20 + len(pos_items) * 10 + restocks * 5))

    actions = []
    if len(pos_items) > 0:
        actions.append(f"Review {len(pos_items)} POS billing exception(s) worth ₹{pos_rupees}.")
    if walkaways > 0:
        actions.append(f"Open a second billing counter at peak hours ({walkaways} queue walk-aways, ~₹{walkaway_rupees} lost).")
    if restocks > 0:
        actions.append(f"Restock {restocks} empty shelf zone(s) flagged by cameras.")
    if concealments > 0:
        actions.append(f"Inspect {concealments} high-priority concealment alert(s) and export Evidence Pack.")
    if not actions:
        actions.append("All retail operations look healthy today. Keep cameras online and review evening summary.")

    return jsonify({
        "cameras_total": len(cams),
        "cameras_online": sum(1 for c in cams if c.status == "online"),
        "events_24h": len(events),
        "queue_walkaways": walkaways,
        "concealment_alerts": concealments,
        "shelf_restock_alerts": restocks,
        "pos_exceptions_count": len(pos_items),
        "pos_exceptions_rupees": pos_rupees,
        "estimated_total_leak_rupees": total_leak_rupees,
        "money_leakage_score": leakage_score,
        "recommended_actions": actions[:3],
    })


@vertical_bp.post("/cameras/<int:camera_id>/cash-drawer-check")
@jwt_required()
def cash_drawer_without_bill_check(camera_id: int):
    """Flag cash-drawer/counter activity when no matching POS bill occurred in the time window."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    drawer_opened = bool(payload.get("drawer_opened", True))
    has_matching_bill = bool(payload.get("has_matching_bill", False))
    est_rupees = float(payload.get("estimated_rupees", 500.0))

    alert_triggered = drawer_opened and not has_matching_bill
    event_id = None
    if alert_triggered:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="no_bill_cash_drawer_open",
            severity="high",
            meta_json={"drawer_opened": True, "has_matching_bill": False, "estimated_rupees": est_rupees},
        )
        db.session.add(evt)
        db.session.commit()
        event_id = evt.id

    return jsonify({
        "camera_id": cam.id,
        "alert_triggered": alert_triggered,
        "estimated_rupees_at_risk": est_rupees if alert_triggered else 0.0,
        "event_id": event_id,
    })


@vertical_bp.post("/cameras/<int:camera_id>/opening-check")
@jwt_required()
def retail_opening_check(camera_id: int):
    """Verify store opening SLA & counter staffing."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = check_store_opening_sla(
        actual_open_minute=int(payload.get("actual_open_minute", 545)),
        scheduled_open_minute=int(payload.get("scheduled_open_minute", 540)),
        staff_present=int(payload.get("staff_present", 1)),
    )
    if res["late"] or res["unstaffed"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="late_opening_or_unstaffed", severity=res["severity"], meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/dwell-check")
@jwt_required()
def retail_dwell_check(camera_id: int):
    """Measure aisle dwell time & checkout conversion."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    dwells = [float(x) for x in (payload.get("dwell_seconds") or [20, 55, 70])]
    purchased = int(payload.get("purchased_count", 1))
    return jsonify(analyze_aisle_dwell(dwells, purchased_count=purchased))


@vertical_bp.post("/cameras/<int:camera_id>/delivery-count")
@jwt_required()
def retail_delivery_count(camera_id: int):
    """Verify unloaded vendor crates vs invoice quantity."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = verify_vendor_delivery(
        counted_crates=int(payload.get("counted_crates", 10)),
        expected_crates=int(payload.get("expected_crates", 10)),
        unit_value_rupees=float(payload.get("unit_value_rupees", 400.0)),
    )
    if res["short_delivery_dispute"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="short_delivery_dispute", severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/restricted-cabinet")
@jwt_required()
def pharmacy_restricted_cabinet(camera_id: int):
    """Pharmacy Schedule-H cabinet access check."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = check_pharmacy_restricted_cabinet(
        cabinet_opened=bool(payload.get("cabinet_opened", True)),
        pharmacist_present=bool(payload.get("pharmacist_present", False)),
    )
    if res["schedule_h_breach"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="schedule_h_breach", severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/jewellery-security")
@jwt_required()
def jewellery_security_check(camera_id: int):
    """Jewellery unattended tray & vault dual-control security check."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = check_jewellery_security(
        tray_on_counter=bool(payload.get("tray_on_counter", True)),
        unattended_seconds=float(payload.get("unattended_seconds", 40.0)),
        staff_count=int(payload.get("staff_count", 0)),
        vault_opened=bool(payload.get("vault_opened", False)),
    )
    if res["alert_triggered"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type=res["alerts"][0], severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.get("/retail/whatsapp-pnl-card")
@jwt_required()
def retail_whatsapp_pnl_card():
    """Return a ready-to-send EN/TA/HI WhatsApp Morning P&L Leak Card for the retail org."""
    from datetime import timedelta
    org_id = _org_id()
    lang = (request.args.get("lang") or "en").strip().lower()
    org = db.session.get(Organization, org_id)
    since = _utcnow() - timedelta(hours=24)

    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()
    pos_items = PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= since).all()

    walkaways = sum(1 for e in events if e.type == "queue_walkaway")
    restocks = sum(1 for e in events if e.type == "shelf_restock_needed")
    leak_rupees = round(sum(p.amount_rupees for p in pos_items) + walkaways * 250, 2)
    top_action = f"Review {len(pos_items)} POS exception(s) & {walkaways} walk-away(s)." if (pos_items or walkaways) else "All counters running smoothly."

    card = format_retail_whatsapp_pnl_card(
        org_name=org.name if org else "Your Shop",
        leak_rupees=leak_rupees,
        walkaways=walkaways,
        pos_count=len(pos_items),
        restocks=restocks,
        top_action=top_action,
        lang=lang,
    )
    return jsonify({"language": lang, "whatsapp_card": card, "leak_rupees": leak_rupees})


@vertical_bp.get("/restaurant/command-center")
@jwt_required()
def restaurant_command_center():
    """Unified Restaurant & Cloud Kitchen Cockpit: rider SLA, hygiene, packing proofs, POS voids & summary."""
    from datetime import timedelta
    org_id = _org_id()
    lang = (request.args.get("lang") or "en").strip().lower()
    org = db.session.get(Organization, org_id)
    since = _utcnow() - timedelta(hours=24)

    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()
    pos_items = PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= since).all()

    packing_proofs = sum(1 for e in events if e.type == "packing_proof")
    slow_resets = sum(1 for e in events if e.type == "slow_table_reset")
    waste_alerts = sum(1 for e in events if e.type == "kitchen_waste_alert")
    fire_alerts = sum(1 for e in events if e.type == "fire_detected")
    pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)

    actions = []
    if len(pos_items) > 0:
        actions.append(f"Audit {len(pos_items)} Petpooja/POS void(s) worth ₹{pos_rupees}.")
    if slow_resets > 0:
        actions.append(f"Speed up table clearing ({slow_resets} slow reset(s) flagged).")
    if waste_alerts > 0:
        actions.append(f"Clear kitchen waste/dish-pit ({waste_alerts} overflow alert(s)).")
    if not actions:
        actions.append("Kitchen & handover counter running smoothly today.")

    card = build_restaurant_summary_card(
        org_name=org.name if org else "Your Kitchen",
        rider_breaches=0,
        hygiene_fails=waste_alerts,
        packing_proofs=packing_proofs,
        pos_voids_rupees=pos_rupees,
        lang=lang,
    )
    return jsonify({
        "cameras_total": len(cams),
        "cameras_online": sum(1 for c in cams if c.status == "online"),
        "events_24h": len(events),
        "packing_proofs": packing_proofs,
        "slow_table_resets": slow_resets,
        "waste_alerts": waste_alerts,
        "fire_alerts": fire_alerts,
        "pos_exceptions_count": len(pos_items),
        "pos_exceptions_rupees": pos_rupees,
        "recommended_actions": actions[:3],
        "whatsapp_summary": card,
    })


@vertical_bp.post("/cameras/<int:camera_id>/table-turnaround")
@jwt_required()
def restaurant_table_turnaround(camera_id: int):
    """Track dining duration, table reset delay, and log slow_table_reset."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = analyze_table_turnaround(
        dining_minutes=[float(x) for x in (payload.get("dining_minutes") or [32, 40, 28])],
        reset_minutes=[float(x) for x in (payload.get("reset_minutes") or [3, 8, 4])],
        max_reset_sla_min=float(payload.get("max_reset_sla_min") or 5.0),
    )
    if res["slow_resets"] > 0:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="slow_table_reset", severity="low", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/waste-monitor")
@jwt_required()
def restaurant_waste_monitor(camera_id: int):
    """Monitor kitchen waste bin / dish-pit clutter & overflow."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    if payload.get("simulate_overflow"):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        for y in range(10, 230, 8):
            cv2.line(frame, (10, y), (310, y + 4), (240, 240, 240), 2)
    else:
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
        if not res.success or frame is None:
            return jsonify(res.to_dict()), 502

    out = check_waste_zone(frame, fill_threshold=float(payload.get("fill_threshold") or 0.15))
    if out["waste_overflow"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="kitchen_waste_alert", severity="medium", meta_json=out)
        db.session.add(evt)
        db.session.commit()
        out["event_id"] = evt.id
    return jsonify(out)


@vertical_bp.post("/cameras/<int:camera_id>/packing-proof")
@jwt_required()
def restaurant_packing_proof(camera_id: int):
    """Log packing-station video proof tied to Swiggy/Zomato order_id against missing-item claims."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    order_id = (payload.get("order_id") or "").strip()
    if not order_id:
        return jsonify({"error": "order_id is required"}), 400
    items_count = int(payload.get("items_count") or 1)
    platform = (payload.get("platform") or "Swiggy/Zomato").strip()

    evt = Event(
        organization_id=org_id,
        camera_id=cam.id,
        type="packing_proof",
        severity="low",
        meta_json={"order_id": order_id, "items_count": items_count, "platform": platform},
    )
    db.session.add(evt)
    db.session.commit()
    return jsonify({"recorded": True, "order_id": order_id, "platform": platform, "event_id": evt.id}), 201


@vertical_bp.post("/cameras/<int:camera_id>/rush-hour-check")
@jwt_required()
def restaurant_rush_hour_check(camera_id: int):
    """Evaluate rush-hour customer+rider load vs active kitchen/counter staff."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = evaluate_rush_hour_staffing(
        waiting_customers_and_riders=int(payload.get("waiting_load", 10)),
        active_staff=int(payload.get("active_staff", 2)),
    )
    if res["understaffed"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="rush_hour_understaffed", severity="medium", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.post("/cameras/<int:camera_id>/cold-storage-check")
@jwt_required()
def restaurant_cold_storage_check(camera_id: int):
    """Monitor freezer/cold-storage/bar-store door open duration & after-hours access."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    payload = request.get_json(silent=True) or {}
    res = check_cold_storage_door(
        door_open_seconds=float(payload.get("door_open_seconds", 150.0)),
        after_hours=bool(payload.get("after_hours", False)),
    )
    if res["alert_triggered"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="cold_storage_alert", severity=res["severity"], meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.get("/restaurant/fssai-audit")
@jwt_required()
def restaurant_fssai_audit():
    """Compile daily FSSAI Food-Safety & Hygiene Audit Log for the restaurant/kitchen."""
    from datetime import timedelta
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    since = _utcnow() - timedelta(hours=24)
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()

    waste_alerts = sum(1 for e in events if e.type == "kitchen_waste_alert")
    cold_alerts = sum(1 for e in events if e.type == "cold_storage_alert")
    fire_alerts = sum(1 for e in events if e.type == "fire_detected")
    packing_proofs = sum(1 for e in events if e.type == "packing_proof")

    score = max(0, 100 - waste_alerts * 15 - cold_alerts * 20 - fire_alerts * 30)
    return jsonify({
        "organization_name": org.name if org else "Kitchen",
        "fssai_compliance_score": score,
        "verdict": "PASS" if score >= 80 else "ACTION_REQUIRED",
        "checks": {
            "waste_zone_alerts": waste_alerts,
            "cold_storage_alerts": cold_alerts,
            "fire_safety_alerts": fire_alerts,
            "packing_proofs_logged": packing_proofs,
        },
        "highlights": [e.to_dict() for e in events[:5]],
    })
    return jsonify({"organization": org.to_dict() if org else None, "pack": pack, "created_zones": created_zones})
