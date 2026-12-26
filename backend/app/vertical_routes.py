"""Phase 4: Multi-tenant Vertical AI Packs (Retail Queue, Factory PPE, Warehouse ALPR, ONVIF)."""

from datetime import datetime, timezone
import uuid

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.validation import need, optional_float
from backend.app.frames import decode_image_b64, frame_from_request
from backend.app.models import AuditLog, Camera, Event, Organization, PosException, Site, Zone
from edge_core.analytics import analyze_queue_and_walkaways
from edge_core.crypto import decrypt_secret
from edge_core.custom_watcher import evaluate_watch_prompt
from edge_core.fall_detection import analyse_fall_from_boxes, analyse_frame_for_fall
from edge_core.hospitality import analyze_rider_handover, check_kitchen_hygiene
from edge_core.ocr_alpr import detect_plate_regions
from edge_core.onvif_discovery import discover_onvif_cameras
from edge_core.placement import analyze_camera_placement
from edge_core.privacy import blur_faces
from edge_core.recommender import LOCATION_TEMPLATES, METRIC_CATALOGUE, recommend_metrics_quiz
from edge_core.restaurant_ops import (
    analyze_table_turnaround,
    build_restaurant_summary_card,
    check_cold_storage_door,
    check_waste_zone,
    evaluate_rush_hour_staffing,
)
from edge_core.retail_ops import (
    analyze_aisle_dwell,
    check_store_opening_sla,
    verify_vendor_delivery,
)
from edge_core.retail_vision import detect_shelf_gaps
from edge_core.safety import evaluate_safety_ppe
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

    if isinstance(payload.get("frames_b64"), list) and payload["frames_b64"]:
        frames = [decode_image_b64(f) for f in payload["frames_b64"]]
        if any(f is None for f in frames):
            return jsonify({"error": "Invalid image data"}), 400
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
        avg_ticket_rupees=optional_float(payload, "avg_ticket_rupees"),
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

    frame, err = frame_from_request(cam, payload)
    if err:
        return err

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
    if not payload.get("image_b64"):
        return jsonify({"error": "image_b64 is required (upload a gate camera frame)"}), 400
    frame = decode_image_b64(payload["image_b64"])
    if frame is None:
        return jsonify({"error": "Invalid image data"}), 400
    return jsonify(detect_plate_regions(frame))


@vertical_bp.post("/cameras/onvif-discover")
@jwt_required()
def onvif_discover():
    """Look for ONVIF cameras on the network this server is on. Phase 12: only when the server is allowed to reach
    shop-network addresses (ALLOW_PRIVATE_RTSP_IPS, which must be false on a cloud server); otherwise this would map
    the hosting provider's network. Shops find cameras with the shop PC's scan instead."""
    from flask import current_app

    if not current_app.config.get("ALLOW_PRIVATE_RTSP_IPS", True):
        return jsonify({"error": "This server is not on your shop network. Find cameras with the shop PC "
                                 "(Cameras & Sites → Add camera → Scan).", "reason_code": "DISCOVERY_ON_SHOP_PC"}), 409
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
    """Clinic / eldercare fall detection from bounding boxes, an uploaded image or a live snapshot."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    if isinstance(payload.get("boxes"), list):
        result = analyse_fall_from_boxes(payload["boxes"])
    else:
        frame, err = frame_from_request(cam, payload)
        if err:
            return err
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
    """Rider handover wait times (owner-entered) and kitchen picture measurements (not a hygiene verdict)."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    waits = [float(x) for x in (payload.get("rider_wait_seconds") or [])]
    sla = float(payload.get("sla_seconds") or 180.0)
    rider_stats = analyze_rider_handover(waits, sla_seconds=sla)

    frame, err = frame_from_request(cam, payload)
    if err:
        return err

    picture = check_kitchen_hygiene(frame)
    return jsonify({"camera_id": cam.id, "rider_handover": rider_stats, "kitchen_picture": picture})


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


@vertical_bp.post("/cameras/<int:camera_id>/shelf-gap")
@jwt_required()
def shelf_gap_check(camera_id: int):
    """Detect empty retail shelf slots needing restock from an uploaded image or live snapshot."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    frame, err = frame_from_request(cam, payload)
    if err:
        return err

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


@vertical_bp.get("/retail/command-center")
@jwt_required()
def retail_command_center():
    """Unified Retail Owner Cockpit: measured counts from events and POS exception amounts only.

    No rupee value is invented for camera events; money figures come from imported POS data.
    """
    from datetime import timedelta
    org_id = _org_id()
    since = _utcnow() - timedelta(hours=24)

    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since).all()
    pos_items = PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= since).all()

    walkaways = sum(1 for e in events if e.type == "queue_walkaway")
    restocks = sum(1 for e in events if e.type == "shelf_restock_needed")
    pos_rupees = round(sum(p.amount_rupees for p in pos_items), 2)

    actions = []
    if len(pos_items) > 0:
        actions.append(f"Review {len(pos_items)} POS billing exception(s) totalling ₹{pos_rupees} (needs human review).")
    if walkaways > 0:
        actions.append(f"Consider a second billing counter at peak hours ({walkaways} queue walk-aways seen).")
    if restocks > 0:
        actions.append(f"Restock {restocks} empty shelf zone(s) flagged by cameras.")
    if not actions:
        actions.append("No retail exceptions in the last 24 hours.")

    return jsonify({
        "cameras_total": len(cams),
        "cameras_online": sum(1 for c in cams if c.status == "online"),
        "events_24h": len(events),
        "queue_walkaways": walkaways,
        "shelf_restock_alerts": restocks,
        "pos_exceptions_count": len(pos_items),
        "pos_exceptions_rupees": pos_rupees,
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
    drawer_opened = need(payload, "drawer_opened", bool)
    has_matching_bill = need(payload, "has_matching_bill", bool)
    est_rupees = optional_float(payload, "estimated_rupees")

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
        "estimated_rupees_at_risk": est_rupees if alert_triggered else None,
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
        actual_open_minute=need(payload, "actual_open_minute", int),
        scheduled_open_minute=need(payload, "scheduled_open_minute", int),
        staff_present=need(payload, "staff_present", int),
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
    dwells = [float(x) for x in need(payload, "dwell_seconds")]
    purchased = need(payload, "purchased_count", int)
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
        counted_crates=need(payload, "counted_crates", int),
        expected_crates=need(payload, "expected_crates", int),
        unit_value_rupees=optional_float(payload, "unit_value_rupees"),
    )
    if res["short_delivery_dispute"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="short_delivery_dispute", severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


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
        dining_minutes=[float(x) for x in need(payload, "dining_minutes")],
        reset_minutes=[float(x) for x in need(payload, "reset_minutes")],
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
    frame, err = frame_from_request(cam, payload)
    if err:
        return err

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
        waiting_customers_and_riders=need(payload, "waiting_load", int),
        active_staff=need(payload, "active_staff", int),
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
        door_open_seconds=need(payload, "door_open_seconds", float),
        after_hours=bool(payload.get("after_hours", False)),
    )
    if res["alert_triggered"]:
        evt = Event(organization_id=org_id, camera_id=cam.id, type="cold_storage_alert", severity=res["severity"], meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@vertical_bp.get("/verticals/catalogue")
@jwt_required()
def verticals_metric_catalogue():
    """Return the Phase 5 metric catalogue (with reliability grades), location templates, and core 3 packs."""
    return jsonify(
        {
            "metrics": METRIC_CATALOGUE,
            "location_templates": list(LOCATION_TEMPLATES.values()),
            "packs": {k: VERTICAL_PACKS[k] for k in ("retail", "restaurant", "factory", "warehouse") if k in VERTICAL_PACKS},
        }
    )


@vertical_bp.post("/verticals/recommend")
@jwt_required()
def recommend_vertical_metrics():
    """Run onboarding quiz recommender (5-8 metrics) with optional camera-placement check."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}

    placement_result = None
    cam_id = payload.get("camera_id")
    if payload.get("image_b64"):
        frame = decode_image_b64(payload["image_b64"])
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
        placement_result = analyze_camera_placement(frame)
    elif cam_id is not None:
        cam = Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
        if not cam:
            return jsonify({"error": "Camera not found"}), 404
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        fr, res = grab_snapshot(rtsp_url, timeout_seconds=5.0)
        if res.success and fr is not None:
            placement_result = analyze_camera_placement(fr)

    rec = recommend_metrics_quiz(
        business_type=str(payload.get("business_type") or "retail"),
        goals=payload.get("goals") if isinstance(payload.get("goals"), list) else [],
        camera_location=str(payload.get("camera_location") or "counter"),
        lighting=str(payload.get("lighting") or "good"),
        has_pos_csv=bool(payload.get("has_pos_csv", False)),
        placement_result=placement_result,
    )
    loc_id = str(payload.get("location_template_id") or "").strip()
    if loc_id in LOCATION_TEMPLATES:
        rec["location_template"] = LOCATION_TEMPLATES[loc_id]
    return jsonify(rec)


@vertical_bp.post("/verticals/location-template")
@jwt_required()
def apply_location_template():
    """Apply regional business hours, quiet hours, and site timezone from LOCATION_TEMPLATES."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    tid = str(payload.get("template_id") or "").strip()
    if tid not in LOCATION_TEMPLATES:
        return jsonify({"error": f"Unknown location template '{tid}'"}), 400

    tpl = LOCATION_TEMPLATES[tid]
    org = db.session.get(Organization, org_id)
    if org:
        org.quiet_hours_start = tpl["quiet_hours_start"]
        org.quiet_hours_end = tpl["quiet_hours_end"]

    site_id = payload.get("site_id")
    updated_site = None
    if site_id is not None:
        site = Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
        if not site:
            return jsonify({"error": "Site not found"}), 404
        site.timezone = tpl["timezone"]
        updated_site = site.to_dict()

    db.session.add(
        AuditLog(
            organization_id=org_id,
            action="APPLY_LOCATION_TEMPLATE",
            detail=f"Applied location template '{tid}' ({tpl['timezone']}, lang={tpl['language']})",
        )
    )
    db.session.commit()
    return jsonify({"template": tpl, "organization": org.to_dict() if org else None, "site": updated_site})


