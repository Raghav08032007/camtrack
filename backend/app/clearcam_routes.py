"""Phases 1-6: ClearCam NVR Hub, E2EE Roundtrip, Visual Search, VLM Push, Timeline, Floorplan & Emergency Share."""

import base64

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.cloud_ai import require_cloud_ai_opt_in
from backend.app.extensions import db
from backend.app.validation import need
from backend.app.models import Camera, Event, Organization
from edge_core.clearcam_nvr import (
    build_cross_camera_path,
    build_nvr_timeline,
    check_unmanned_desk,
    create_emergency_share_token,
    filter_staff_uniform,
    verify_emergency_share_token,
)
from edge_core.semantic_search import visual_search_events
from edge_core.web_push import (
    build_push_notification,
    list_push_subscriptions,
    register_push_subscription,
    summarize_alert_with_vlm,
)

clearcam_bp = Blueprint("clearcam", __name__, url_prefix="/api/clearcam")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@clearcam_bp.post("/e2ee-clip-roundtrip")
@jwt_required()
def cc_e2ee_roundtrip():
    storage = current_app.config["STORAGE"]
    fkey = current_app.config["FERNET_KEY"]
    sample = b"CAMTRACK_E2EE_CLIP_SAMPLE_BYTES"
    key = f"org_{_org_id()}/e2ee/verify_sample.bin.enc"
    storage.save_encrypted_bytes(key, sample, fkey)
    decrypted = storage.read_decrypted_bytes(key, fkey)
    return jsonify({"e2ee_verified": decrypted == sample, "storage_key": key})


@clearcam_bp.post("/visual-search")
@jwt_required()
def cc_visual_search():
    p = request.get_json(silent=True) or {}
    if p.get("image_base64"):
        blocked = require_cloud_ai_opt_in("clearcam visual-search reference image")
        if blocked:
            return blocked
    events = [
        e.to_dict()
        for e in Event.query.filter_by(organization_id=_org_id()).order_by(Event.occurred_at.desc()).limit(100).all()
    ]
    return jsonify(visual_search_events(
        query_text=str(p.get("query") or ""),
        reference_image_b64=p.get("image_base64"),
        events=events,
        top_k=int(p.get("top_k", 10)),
    ))


@clearcam_bp.post("/vlm-summarize")
@jwt_required()
def cc_vlm_summarize():
    p = request.get_json(silent=True) or {}
    img_bytes = base64.b64decode(p["image_base64"]) if p.get("image_base64") else None
    if img_bytes:
        blocked = require_cloud_ai_opt_in(f"clearcam vlm-summarize event_type={p.get('event_type')}")
        if blocked:
            return blocked
    return jsonify(summarize_alert_with_vlm(
        snapshot_bytes=img_bytes,
        event_type=str(p.get("event_type") or "intrusion"),
        camera_name=str(p.get("camera_name") or "Main Cam"),
        vertical=str(p.get("vertical") or "general"),
    ))


@clearcam_bp.post("/push/subscribe")
@jwt_required()
def cc_push_subscribe():
    p = request.get_json(silent=True) or {}
    return jsonify(register_push_subscription(_org_id(), p))


@clearcam_bp.post("/push/test")
@jwt_required()
def cc_push_test():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    notif = build_push_notification(
        title=str(p.get("title") or "CamTrack AI Alert"),
        body=str(p.get("body") or "Person detected in restricted zone."),
        severity=str(p.get("severity") or "high"),
    )
    return jsonify({"notification": notif, "subscribers": len(list_push_subscriptions(org_id))})


@clearcam_bp.get("/nvr-timeline")
@jwt_required()
def cc_nvr_timeline():
    hours = int(request.args.get("hours", 24))
    events = [
        e.to_dict()
        for e in Event.query.filter_by(organization_id=_org_id()).order_by(Event.occurred_at.desc()).limit(200).all()
    ]
    return jsonify(build_nvr_timeline(events, hours=hours))


@clearcam_bp.post("/unmanned-desk")
@jwt_required()
def cc_unmanned_desk():
    p = request.get_json(silent=True) or {}
    return jsonify(check_unmanned_desk(
        person_count=need(p, "person_count", int),
        absent_minutes=need(p, "absent_minutes", float),
        threshold_minutes=float(p.get("threshold_minutes", 5.0)),
    ))


@clearcam_bp.post("/staff-filter")
@jwt_required()
def cc_staff_filter():
    p = request.get_json(silent=True) or {}
    dets = need(p, "detections")
    return jsonify(filter_staff_uniform(None, dets))


@clearcam_bp.get("/floorplan")
@jwt_required()
def cc_get_floorplan():
    org = db.session.get(Organization, _org_id())
    fp = (org.floorplan_json if org and org.floorplan_json else None) or {
        "name": "Main Site Floorplan",
        "image_url": "/images/hero-vision.jpg",
        "pins": [],
    }
    return jsonify(fp)


@clearcam_bp.post("/floorplan")
@jwt_required()
def cc_save_floorplan():
    p = request.get_json(silent=True) or {}
    org = db.session.get(Organization, _org_id())
    fp = {
        "name": str(p.get("name") or "Main Site Floorplan"),
        "image_url": str(p.get("image_url") or "/images/hero-vision.jpg"),
        "pins": list(p.get("pins") or []),
    }
    if org:
        org.floorplan_json = fp
        db.session.commit()
    return jsonify(fp)


@clearcam_bp.get("/cross-cam-path")
@jwt_required()
def cc_cross_cam_path():
    events = [
        e.to_dict()
        for e in Event.query.filter_by(organization_id=_org_id()).order_by(Event.occurred_at.desc()).limit(30).all()
    ]
    return jsonify(build_cross_camera_path(events))


@clearcam_bp.post("/emergency-share")
@jwt_required()
def cc_create_emergency_share():
    p = request.get_json(silent=True) or {}
    cam_id = need(p, "camera_id", int)
    if not Camera.query.filter_by(id=cam_id, organization_id=_org_id()).first():
        return jsonify({"error": "Camera not found"}), 404
    ttl = int(p.get("ttl_minutes") or 30)
    secret = current_app.config["JWT_SECRET_KEY"]
    return jsonify(create_emergency_share_token(_org_id(), cam_id, secret, ttl_minutes=ttl))


@clearcam_bp.get("/emergency-view/<token>")
def cc_view_emergency_share(token: str):
    ok, org_id, cam_id = verify_emergency_share_token(token, current_app.config["JWT_SECRET_KEY"])
    if not ok:
        return jsonify({"error": "Invalid or expired emergency link"}), 403
    cam = Camera.query.filter_by(id=cam_id, organization_id=org_id).first()
    return jsonify({
        "authorized": True,
        "org_id": org_id,
        "camera_id": cam_id,
        "camera_name": cam.name if cam else f"Camera #{cam_id}",
        "status": cam.status if cam else "unknown",
    })


@clearcam_bp.post("/retention-policy")
@jwt_required()
def cc_set_retention():
    p = request.get_json(silent=True) or {}
    days = max(1, min(365, int(p.get("retention_days", 30))))
    max_gb = max(0.001, min(10000.0, float(p.get("max_storage_gb", 50.0))))
    org = db.session.get(Organization, _org_id())
    if org:
        org.retention_days = days
        org.max_storage_gb = max_gb
        db.session.commit()
    return jsonify({"organization_id": _org_id(), "retention_days": days, "max_storage_gb": max_gb})


@clearcam_bp.get("/retention-policy")
@jwt_required()
def cc_get_retention():
    org = db.session.get(Organization, _org_id())
    return jsonify({
        "organization_id": _org_id(),
        "retention_days": org.retention_days if org else 30,
        "max_storage_gb": org.max_storage_gb if org else 50.0,
    })


@clearcam_bp.post("/enforce-retention")
@jwt_required()
def cc_enforce_retention():
    org = db.session.get(Organization, _org_id())
    days = org.retention_days if org else 30
    max_gb = org.max_storage_gb if org else 50.0
    p = request.get_json(silent=True) or {}
    max_bytes = int(p.get("max_bytes_override") or (max_gb * 1024 * 1024 * 1024))
    storage = current_app.config["STORAGE"]
    result = storage.enforce_retention(f"org_{_org_id()}", max_bytes=max_bytes, retention_days=days)
    return jsonify({"organization_id": _org_id(), "retention_days": days, "max_storage_gb": max_gb, **result})


@clearcam_bp.get("/nvr-segments")
@jwt_required()
def cc_list_nvr_segments():
    from edge_core.nvr_recorder import ContinuousRingRecorder
    cam_id = request.args.get("camera_id", type=int)
    rec = ContinuousRingRecorder()
    return jsonify({"segments": rec.list_segments(camera_id=cam_id)}), 200
