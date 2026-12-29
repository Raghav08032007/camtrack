"""Multi-tenant JWT-authenticated REST API routes for the Camera CCTV CRM."""

from datetime import datetime, timedelta, timezone
import re
import secrets

import cv2
from flask import Blueprint, Response, current_app, jsonify, request, send_file
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app.edge_routes import hash_api_key
from backend.app.cloud_ai import require_cloud_ai_opt_in
from backend.app.validation import id_arg, int_arg
from backend.app.extensions import db
from backend.app.camera_status import set_camera_status
from backend.app.models import (
    AlertChannel,
    AuditLog,
    Camera,
    EdgeAgent,
    Event,
    Organization,
    PairingCode,
    Site,
    User,
    Zone,
)
from edge_core.catalog import OPEN_SOURCE_MODULES
from edge_core.colibri_client import ask_colibri_copilot, verify_snapshot_with_colibri
from edge_core.crypto import decrypt_secret, encrypt_secret, mask_rtsp_url
from edge_core.feature_registry import get_registry_summary
from edge_core.gemini_vision import analyze_cctv_frame_with_gemini, ask_gemini_copilot
from edge_core.paths import list_brands
from edge_core.pta_analyzer import analyze_people_things_actions, build_owner_requirement_report
from edge_core.privacy import blur_faces
from edge_core.qr_onboarding import decode_qr_from_frame, parse_qr_payload, render_qr_svg
from backend.app.netsafety import save_check
from edge_core.stream import RTSP_PRESETS, build_rtsp_url, encode_jpeg, grab_snapshot, test_connection, validate_rtsp_url
from backend.app.billing import limit_reached

api_bp = Blueprint("api", __name__, url_prefix="/api")


SITE_PAIRING_CODES_PER_15_MIN = 5


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _user_id() -> int:
    return int(get_jwt_identity())


def _audit(action: str, detail: str) -> None:
    db.session.add(
        AuditLog(
            organization_id=_org_id(),
            user_id=_user_id(),
            action=action,
            detail=detail,
        )
    )


@api_bp.get("/health")
def api_health():
    return jsonify({"status": "ok"})


@api_bp.get("/features/registry")
def api_feature_registry():
    return jsonify(get_registry_summary())


@api_bp.get("/brands")
def api_brands():
    return jsonify({"brands": list_brands()})


@api_bp.get("/modules")
@jwt_required()
def api_modules():
    return jsonify({"modules": OPEN_SOURCE_MODULES})


@api_bp.get("/dashboard")
@jwt_required()
def get_dashboard():
    org_id = _org_id()
    today_start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    cameras = Camera.query.filter_by(organization_id=org_id).all()
    events_today = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= today_start, ~Event.type.in_(["service_observation", "service_journey"])).count()
    recent_events = (
        Event.query.filter_by(organization_id=org_id).filter(~Event.type.in_(["service_observation", "service_journey"])).order_by(Event.occurred_at.desc()).limit(6).all()
    )

    online = sum(1 for c in cameras if c.status == "online")
    offline = sum(1 for c in cameras if c.status != "online")
    high_today = Event.query.filter(
        Event.organization_id == org_id,
        Event.occurred_at >= today_start,
        Event.severity == "high",
    ).count()
    down_feedback = Event.query.filter(
        Event.organization_id == org_id,
        Event.occurred_at >= today_start,
        Event.feedback == "down",
    ).count()
    return jsonify(
        {
            "events_today": events_today,
            "high_severity_today": high_today,
            "false_alerts_marked_today": down_feedback,
            "cameras_total": len(cameras),
            "cameras_online": online,
            "cameras_offline": offline,
            "recent_events": [e.to_dict() for e in recent_events],
        }
    )


# --- Sites ---
@api_bp.get("/sites")
@jwt_required()
def list_sites():
    from backend.app.branches import scope

    q = Site.query.filter_by(organization_id=_org_id())
    if scope() is not None:  # a branch-limited login sees only its branches
        q = q.filter(Site.id.in_(scope() or [-1]))
    sites = q.order_by(Site.created_at.asc()).all()
    return jsonify({"sites": [s.to_dict() for s in sites]})


@api_bp.post("/sites")
@jwt_required()
def create_site():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    site = Site(
        organization_id=_org_id(),
        name=name,
        address=(payload.get("address") or "").strip(),
        timezone=(payload.get("timezone") or "Asia/Kolkata").strip(),
    )
    db.session.add(site)
    _audit("CREATE_SITE", f"Created site '{name}'")
    db.session.commit()
    return jsonify(site.to_dict()), 201


@api_bp.delete("/sites/<int:site_id>")
@jwt_required()
def delete_site(site_id: int):
    site = Site.query.filter_by(id=site_id, organization_id=_org_id()).first()
    if not site:
        return jsonify({"error": "Site not found"}), 404
    db.session.delete(site)
    _audit("DELETE_SITE", f"Deleted site #{site_id}")
    db.session.commit()
    return jsonify({"deleted": True})


@api_bp.post("/sites/<int:site_id>/pairing-code")
@jwt_required()
def issue_site_pairing_code(site_id: int):
    """Issue a single-use 6-character pairing code (15-min expiry, stored hashed)."""
    role = str(get_jwt().get("role") or "owner")
    if role not in ("owner", "manager"):
        return jsonify({"error": "Only owners or managers can generate pairing codes."}), 403

    site = Site.query.filter_by(id=site_id, organization_id=_org_id()).first()
    if not site:
        return jsonify({"error": "Site not found"}), 404

    recent = PairingCode.query.filter(
        PairingCode.site_id == site.id, PairingCode.created_at >= _utcnow() - timedelta(minutes=15)
    ).count()
    if recent >= SITE_PAIRING_CODES_PER_15_MIN:
        return jsonify({
            "error": "Too many pairing codes for this site. Use the latest code or wait 15 minutes.",
            "error_code": "RATE_LIMITED",
        }), 429

    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # excludes ambiguous 0/O/1/I
    raw_code = "".join(secrets.choice(alphabet) for _ in range(6))
    expires_at = _utcnow() + timedelta(minutes=15)
    record = PairingCode(
        organization_id=_org_id(),
        site_id=site.id,
        created_by_user_id=_user_id(),
        code_hash=hash_api_key(raw_code),
        expires_at=expires_at,
    )
    db.session.add(record)
    _audit("ISSUE_PAIRING_CODE", f"Issued 15-min pairing code for site #{site.id}")
    db.session.commit()
    qr_payload = f"camtrack://pair?code={raw_code}&site={site.id}"
    return (
        jsonify(
            {
                "code": raw_code,
                "site_id": site.id,
                "site_name": site.name,
                "expires_at": expires_at.isoformat() + "Z",
                "expires_in_seconds": 900,
                "qr_payload": qr_payload,
                "qr_svg": render_qr_svg(qr_payload),
            }
        ),
        201,
    )


# --- Cameras ---
@api_bp.get("/cameras/rtsp-presets")
@jwt_required()
def get_rtsp_presets():
    """Return Indian & global camera/NVR RTSP URL presets for the onboarding wizard."""
    return jsonify({"presets": RTSP_PRESETS})


@api_bp.post("/cameras/rtsp-presets/build")
@jwt_required()
def build_preset_rtsp_url():
    payload = request.get_json(silent=True) or {}
    preset_id = (payload.get("preset_id") or "").strip()
    ip = (payload.get("ip") or "").strip()
    if not preset_id or not ip:
        return jsonify({"error": "preset_id and ip are required"}), 400
    try:
        url = build_rtsp_url(
            preset_id=preset_id,
            ip=ip,
            user=payload.get("user", "admin"),
            password=payload.get("password", ""),
            port=payload.get("port", ""),
            channel=str(payload.get("channel", "1")),
        )
        return jsonify({"rtsp_url": url, "masked_url": mask_rtsp_url(url)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.put("/cameras/<int:camera_id>/recording")
@jwt_required()
def set_camera_recording(camera_id: int):
    """Turn continuous recording on the edge PC on or off. Only owners and managers; audit-logged."""
    if str(get_jwt().get("role") or "owner") not in ("owner", "manager"):
        return jsonify({"error": "Only owners or managers can turn recording on or off."}), 403
    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    body = request.get_json(silent=True) or {}
    if not isinstance(body.get("enabled"), bool):
        return jsonify({"error": "enabled must be true or false"}), 400
    from backend.app.edge_routes import camera_agent

    if body["enabled"] and camera_agent(cam) is None:
        return jsonify({"error": "Recording runs on a CamTrack box at the shop; connect this camera through one first."}), 409
    cam.recording_enabled = body["enabled"]
    _audit("SET_RECORDING", f"Recording {'on' if body['enabled'] else 'off'} for camera #{cam.id}")
    db.session.commit()
    return jsonify(cam.to_dict())


@api_bp.get("/cameras/<int:camera_id>/stream-url")
@jwt_required()
def get_camera_stream_url(camera_id: int):
    """Where the dashboard gets live frames and a single snapshot for a camera (see live_view.py)."""
    from backend.app.live_view import live_mode

    from backend.app.branches import camera_visible

    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not camera_visible(cam):
        return jsonify({"error": "Camera not found"}), 404
    mode, reason = live_mode(cam)
    return jsonify({
        "camera_id": cam.id,
        "camera_name": cam.name,
        "status": cam.status,
        "live_mode": mode,
        "live_unavailable_reason": reason,
        "live_start_url": f"/api/cameras/{cam.id}/live/start",
        "live_frame_url": f"/api/cameras/{cam.id}/live/frame",
        "snapshot_url": f"/api/cameras/{cam.id}/snapshot",
    })


@api_bp.post("/cameras/test-url")
@jwt_required()
def test_raw_rtsp_url():
    payload = request.get_json(silent=True) or {}
    rtsp_url = (payload.get("rtsp_url") or "").strip()
    res = test_connection(rtsp_url, timeout_seconds=8.0)
    return jsonify(res.to_dict())


@api_bp.post("/cameras/scan-qr")
@jwt_required()
def scan_camera_qr():
    """Decode a QR code from an uploaded image/webcam frame or live RTSP camera frame."""
    from backend.app.frames import decode_image_b64

    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    frame = None

    if payload.get("image_b64"):
        frame = decode_image_b64(payload["image_b64"])
        if frame is None:
            return jsonify({"error": "Invalid image data"}), 400
    elif payload.get("rtsp_url"):
        fr, res = grab_snapshot(str(payload["rtsp_url"]).strip(), timeout_seconds=6.0)
        if not res.success or fr is None:
            return jsonify(res.to_dict()), 502
        frame = fr
    else:
        return jsonify({"error": "Provide image_b64 or rtsp_url to scan for a QR code"}), 400

    raw_text = decode_qr_from_frame(frame)
    if not raw_text:
        return jsonify({"decoded": False, "error": "No readable QR code found in frame. Hold the QR steady in good light and retry."}), 422

    parsed = parse_qr_payload(raw_text)
    created_camera = None

    if bool(payload.get("auto_add")) and parsed.get("rtsp_url"):
        rtsp_url = parsed["rtsp_url"]
        ok_url, err_url = validate_rtsp_url(rtsp_url, allow_private_ips=current_app.config.get("ALLOW_PRIVATE_RTSP_IPS", True))
        if ok_url:
            err_url = save_check(rtsp_url, current_app.config)
            ok_url = err_url is None
        if not ok_url:
            return jsonify({"decoded": True, "parsed": parsed, "error": err_url}), 400
        site_id = payload.get("site_id")
        site = (
            Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
            if site_id
            else Site.query.filter_by(organization_id=org_id).first()
        )
        over = limit_reached(org_id)  # Phase 12: only when billing is enforced
        if over:
            return jsonify({"decoded": True, "parsed": parsed, **over}), 403
        if not site:
            site = Site(organization_id=org_id, name="Main Site")
            db.session.add(site)
            db.session.flush()
        cam = Camera(
            organization_id=org_id,
            site_id=site.id,
            name=str(payload.get("name") or parsed.get("name") or "QR Camera")[:120],
            rtsp_url_encrypted=encrypt_secret(rtsp_url, current_app.config["FERNET_KEY"]),
            rtsp_url_masked=mask_rtsp_url(rtsp_url),
            status="offline",
        )
        db.session.add(cam)
        _audit("CREATE_CAMERA_QR", f"Added camera '{cam.name}' from scanned QR")
        db.session.commit()
        created_camera = cam.to_dict()

    return jsonify({"decoded": True, "parsed": parsed, "camera": created_camera})


@api_bp.post("/cameras/nvr-import")
@jwt_required()
def import_nvr_channels():
    """1-click import of 1..16 channels from a Hikvision or CP Plus/Dahua NVR/DVR."""
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    preset_id = (payload.get("preset_id") or "hikvision").strip()
    ip = (payload.get("ip") or "").strip()
    user = (payload.get("user") or "admin").strip()
    password = payload.get("password") or ""
    channels = min(16, max(1, int(payload.get("channels") or 4)))
    site_id = payload.get("site_id")
    seed_retail_zones = bool(payload.get("seed_retail_zones", True))

    if not ip:
        return jsonify({"error": "ip is required"}), 400

    site = (
        Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
        if site_id
        else Site.query.filter_by(organization_id=org_id).first()
    )
    if not site:
        return jsonify({"error": "Site not found in organization"}), 404

    over = limit_reached(org_id, adding=channels)  # Phase 12: only when billing is enforced
    if over:
        return jsonify(over), 403

    fernet_key = current_app.config.get("FERNET_KEY", "")
    allow_priv = current_app.config.get("ALLOW_PRIVATE_RTSP_IPS", True)
    created_cams = []

    for ch in range(1, channels + 1):
        try:
            url = build_rtsp_url(preset_id=preset_id, ip=ip, user=user, password=password, channel=str(ch))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        valid, err = validate_rtsp_url(url, allow_private_ips=allow_priv)
        if not valid:
            return jsonify({"error": err, "reason_code": "URL_INVALID"}), 400
        blocked = save_check(url, current_app.config)
        if blocked:
            return jsonify({"error": blocked, "reason_code": "URL_BLOCKED"}), 400

        cam = Camera(
            organization_id=org_id,
            site_id=site.id,
            name=f"{preset_id.upper()} Ch {ch}",
            rtsp_url_encrypted=encrypt_secret(url, fernet_key),
            rtsp_url_masked=mask_rtsp_url(url),
            status="offline",
        )
        db.session.add(cam)
        db.session.flush()
        if seed_retail_zones and ch == 1:
            db.session.add(Zone(
                organization_id=org_id,
                camera_id=cam.id,
                name="Billing Counter",
                type="intrusion",
                polygon_json=[{"x": 0.1, "y": 0.15}, {"x": 0.85, "y": 0.15}, {"x": 0.85, "y": 0.85}, {"x": 0.1, "y": 0.85}],
                schedule_json={"always": True},
            ))
        elif seed_retail_zones and ch == 2:
            db.session.add(Zone(
                organization_id=org_id,
                camera_id=cam.id,
                name="Checkout Queue",
                type="count",
                polygon_json=[{"x": 0.15, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.15, "y": 0.8}],
                schedule_json={"always": True},
            ))
        created_cams.append(cam.to_dict())

    _audit("NVR_IMPORT", f"Imported {channels} channels from {preset_id} NVR into site #{site.id}")
    db.session.commit()
    return jsonify({"imported_count": len(created_cams), "cameras": created_cams}), 201


@api_bp.get("/cameras")
@jwt_required()
def list_cameras():
    from backend.app.branches import scope

    q = Camera.query.filter_by(organization_id=_org_id())
    if scope() is not None:
        q = q.filter(Camera.site_id.in_(scope() or [-1]))
    cams = q.order_by(Camera.created_at.desc()).all()
    return jsonify({"cameras": [c.to_dict() for c in cams]})


@api_bp.post("/cameras")
@jwt_required()
def create_camera():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    rtsp_url = (payload.get("rtsp_url") or "").strip()
    site_id = payload.get("site_id")

    if not name or not rtsp_url:
        return jsonify({"error": "name and rtsp_url are required"}), 400

    valid, err = validate_rtsp_url(
        rtsp_url, allow_private_ips=current_app.config.get("ALLOW_PRIVATE_RTSP_IPS", True)
    )
    if not valid:
        return jsonify({"error": err, "reason_code": "URL_INVALID"}), 400
    blocked = save_check(rtsp_url, current_app.config)
    if blocked:
        return jsonify({"error": blocked, "reason_code": "URL_BLOCKED"}), 400

    if site_id:
        site = Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
    else:
        site = Site.query.filter_by(organization_id=org_id).first()
    if not site:
        return jsonify({"error": "Site not found in organization"}), 404

    over = limit_reached(org_id)  # Phase 12: only when billing is enforced
    if over:
        return jsonify(over), 403

    fernet_key = current_app.config.get("FERNET_KEY", "")
    cam = Camera(
        organization_id=org_id,
        site_id=site.id,
        name=name,
        rtsp_url_encrypted=encrypt_secret(rtsp_url, fernet_key),
        rtsp_url_masked=mask_rtsp_url(rtsp_url),
        status="offline",
    )
    db.session.add(cam)
    _audit("CREATE_CAMERA", f"Added camera '{name}' to site #{site.id}")
    db.session.commit()
    return jsonify(cam.to_dict()), 201


@api_bp.get("/cameras/<int:camera_id>")
@jwt_required()
def get_camera(camera_id: int):
    from backend.app.branches import camera_visible

    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not camera_visible(cam):
        return jsonify({"error": "Camera not found"}), 404
    zones = Zone.query.filter_by(camera_id=cam.id, organization_id=_org_id()).all()
    data = cam.to_dict()
    data["zones"] = [z.to_dict() for z in zones]
    return jsonify(data)


@api_bp.delete("/cameras/<int:camera_id>")
@jwt_required()
def delete_camera(camera_id: int):
    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    db.session.delete(cam)
    _audit("DELETE_CAMERA", f"Deleted camera #{camera_id}")
    db.session.commit()
    return jsonify({"deleted": True})


@api_bp.post("/cameras/<int:camera_id>/test")
@jwt_required()
def test_camera(camera_id: int):
    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
    res = test_connection(rtsp_url, timeout_seconds=8.0)
    if res.success:
        set_camera_status(cam, "online", source="test")
        cam.last_seen_at = _utcnow()
        if res.width and res.height:
            cam.resolution = f"{res.width}x{res.height}"
        if res.fps is not None:
            cam.fps = res.fps
    else:
        set_camera_status(cam, "offline", source="test")
    db.session.commit()
    return jsonify({**res.to_dict(), "camera": cam.to_dict()})


@api_bp.get("/cameras/<int:camera_id>/snapshot")
@jwt_required()
def camera_snapshot(camera_id: int):
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
    frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
    if not res.success or frame is None:
        return jsonify(res.to_dict()), 502
    org = db.session.get(Organization, org_id)
    if org and org.privacy_blur_default:
        frame, _ = blur_faces(frame)
    return Response(encode_jpeg(frame), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


# --- Zones ---
@api_bp.get("/cameras/<int:camera_id>/zones")
@jwt_required()
def list_zones(camera_id: int):
    cam = Camera.query.filter_by(id=camera_id, organization_id=_org_id()).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    zones = Zone.query.filter_by(camera_id=cam.id, organization_id=_org_id()).all()
    return jsonify({"zones": [z.to_dict() for z in zones]})


@api_bp.post("/cameras/<int:camera_id>/zones")
@jwt_required()
def create_zone(camera_id: int):
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404

    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    z_type = (payload.get("type") or "intrusion").strip()
    polygon = payload.get("polygon_json") or []
    schedule = payload.get("schedule_json") or {}

    if not name or z_type not in ("intrusion", "line", "count", "queue", "counter", "service", "exit", "dwell", "gate"):
        return jsonify({"error": "Valid name and supported zone type required"}), 400
    min_pts = 2 if z_type == "line" else 3
    if not isinstance(polygon, list) or any(not isinstance(p, dict) or any(type(p.get(k)) not in (int, float) or not 0 <= p[k] <= 1 for k in ("x", "y")) for p in polygon):
        return jsonify({"error": "Polygon points must be normalized x/y coordinates"}), 400
    if len(polygon) < min_pts:
        return jsonify({"error": f"At least {min_pts} points required"}), 400

    zone = Zone(
        organization_id=org_id,
        camera_id=cam.id,
        name=name,
        type=z_type,
        polygon_json=polygon,
        schedule_json=schedule,
    )
    db.session.add(zone)
    _audit("CREATE_ZONE", f"Created {z_type} zone '{name}' on camera #{cam.id}")
    db.session.commit()
    return jsonify(zone.to_dict()), 201


@api_bp.delete("/zones/<int:zone_id>")
@jwt_required()
def delete_zone(zone_id: int):
    zone = Zone.query.filter_by(id=zone_id, organization_id=_org_id()).first()
    if not zone:
        return jsonify({"error": "Zone not found"}), 404
    db.session.delete(zone)
    _audit("DELETE_ZONE", f"Deleted zone #{zone_id}")
    db.session.commit()
    return jsonify({"deleted": True})


# --- Events & Storage ---
@api_bp.get("/events")
@jwt_required()
def list_events():
    """Search events by time, camera, type, severity and rating, newest first, a page at a time.

    Times are ISO 8601 with a zone (the dashboard sends the owner's local time as UTC), so "today" means
    the owner's today, not the server's. Bad input is refused, never silently ignored.
    """
    from backend.app.event_search import filtered_events, page_events

    from backend.app.branches import restrict_events

    query, error = filtered_events(_org_id(), request.args)
    if error:
        return jsonify({"error": error}), 400
    query = restrict_events(query, _org_id())
    page, error = page_events(query, request.args)
    if error:
        return jsonify({"error": error}), 400
    from backend.app.search_vehicle_routes import can_see_plates, redact_plates

    if not can_see_plates():
        page["events"] = [redact_plates(e) for e in page["events"]]
    return jsonify(page)


@api_bp.get("/events/search")
@jwt_required()
def search_events_metadata():
    """Older plain-language search URL; now the Phase 10 search (filters it shows, words it could not use)."""
    from backend.app.search_vehicle_routes import can_see_plates, redact_plates, run_search

    q = str(request.args.get("q") or "").strip()[:200]
    if not q:
        from backend.app.branches import restrict_events

        rows = (restrict_events(Event.query.filter_by(organization_id=_org_id()), _org_id())
                .order_by(Event.occurred_at.desc()).limit(50).all())
        events = [r.to_dict() for r in rows]
        return jsonify({"query": q, "mode": "latest",
                        "events": events if can_see_plates() else [redact_plates(e) for e in events]})
    return jsonify(run_search(_org_id(), q))


@api_bp.get("/events/<int:event_id>")
@jwt_required()
def get_event(event_id: int):
    from backend.app.event_search import label_for

    from backend.app.branches import camera_visible

    evt = Event.query.filter_by(id=event_id, organization_id=_org_id()).first()
    if not evt or not camera_visible(evt.camera):
        return jsonify({"error": "Event not found"}), 404
    from backend.app.search_vehicle_routes import can_see_plates, redact_plates

    body = {**evt.to_dict(), "label": label_for(evt.type)}
    return jsonify(body if can_see_plates() else redact_plates(body))


@api_bp.patch("/events/<int:event_id>/feedback")
@jwt_required()
def update_event_feedback(event_id: int):
    from backend.app.branches import camera_visible

    evt = Event.query.filter_by(id=event_id, organization_id=_org_id()).first()
    if not evt or not camera_visible(evt.camera):
        return jsonify({"error": "Event not found"}), 404
    payload = request.get_json(silent=True) or {}
    fb = payload.get("feedback")
    if fb not in ("up", "down", None):
        return jsonify({"error": "feedback must be 'up', 'down', or null"}), 400
    evt.feedback = fb
    db.session.commit()

    # Compute per-camera/site recommended confidence threshold from real feedback ratio
    cam_events = Event.query.filter_by(organization_id=_org_id(), camera_id=evt.camera_id).all()
    up_cnt = sum(1 for e in cam_events if e.feedback == "up")
    down_cnt = sum(1 for e in cam_events if e.feedback == "down")
    base_thresh = 0.45
    if up_cnt + down_cnt >= 3:
        fp_rate = down_cnt / (up_cnt + down_cnt)
        rec_thresh = round(min(0.80, max(0.35, base_thresh + fp_rate * 0.25)), 2)
    else:
        rec_thresh = base_thresh

    out = evt.to_dict()
    out["recommended_confidence_threshold"] = rec_thresh
    out["feedback_counts"] = {"up": up_cnt, "down": down_cnt}
    return jsonify(out)


@api_bp.get("/org/signage-template")
@jwt_required()
def get_signage_template():
    """Return EN/TA/HI CCTV notice & consent signage templates for shop owners."""
    org = db.session.get(Organization, _org_id())
    name = org.name if org else "This Premises"
    return jsonify({
        "organization": name,
        "privacy_blur_default": bool(org.privacy_blur_default) if org else True,
        "cloud_ai_opt_in": bool(org.cloud_ai_opt_in) if org else False,
        "templates": {
            "en": f"NOTICE: {name} uses CCTV safety & operations monitoring. No face recognition is used.",
            "ta": f"அறிவிப்பு: {name} பாதுகாப்பு மற்றும் செயல்பாட்டு கண்காணிப்புக்காக CCTV பயன்படுத்துகிறது.",
            "hi": f"सूचना: {name} सुरक्षा और संचालन निगरानी के लिए CCTV का उपयोग करता है।",
        },
    })


@api_bp.get("/storage/<path:key>")
@jwt_required()
def serve_storage(key: str):
    """Serve stored snapshots and clips only to their owning tenant."""
    if not key.startswith(f"org_{_org_id()}/") or any(part in (".", "..") for part in key.replace("\\", "/").split("/")):
        return jsonify({"error": "File not found"}), 404
    from backend.app.branches import camera_visible, scope

    if scope() is not None:  # a branch-limited login gets only photos and clips of its branches' events
        evt = Event.query.filter(Event.organization_id == _org_id(),
                                 (Event.snapshot_path == key) | (Event.clip_path == key)).first()
        if evt is None or not camera_visible(evt.camera):
            return jsonify({"error": "File not found"}), 404
    storage = current_app.config["STORAGE"]
    try:
        if not storage.exists(key):
            return jsonify({"error": "File not found"}), 404
        path = storage.get_path(key)
    except ValueError:
        return jsonify({"error": "Invalid path"}), 400
    if key.endswith(".enc"):  # stored encrypted (evidence at rest): decrypted only for the shop's own users
        import mimetypes

        from cryptography.fernet import InvalidToken

        try:
            data = storage.read_media(key, current_app.config["FERNET_KEY"])
        except InvalidToken:
            return jsonify({"error": "This file could not be decrypted with the server's key."}), 500
        mimetype = mimetypes.guess_type(key[:-4])[0] or "application/octet-stream"
        return Response(data, mimetype=mimetype, headers={"Cache-Control": "private, max-age=86400"})
    return send_file(path, conditional=True)


# --- Edge Agents & Settings ---
@api_bp.get("/edge-agents")
@jwt_required()
def list_edge_agents():
    agents = EdgeAgent.query.filter_by(organization_id=_org_id()).order_by(EdgeAgent.created_at.desc()).all()
    counts = dict(db.session.query(Camera.edge_agent_id, db.func.count(Camera.id)).filter(
        Camera.organization_id == _org_id(), Camera.edge_agent_id.isnot(None)).group_by(Camera.edge_agent_id).all())
    return jsonify({"edge_agents": [{**a.to_dict(), "camera_count": counts.get(a.id, 0)} for a in agents]})


@api_bp.post("/edge-agents")
@jwt_required()
def create_edge_agent():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400

    site_id = payload.get("site_id")
    if site_id:
        site = Site.query.filter_by(id=int(site_id), organization_id=org_id).first()
        if not site:
            return jsonify({"error": "Site not found"}), 404

    raw_key = f"ct_{secrets.token_urlsafe(24)}"
    agent = EdgeAgent(
        organization_id=org_id,
        site_id=int(site_id) if site_id else None,
        name=name,
        api_key_hash=hash_api_key(raw_key),
    )
    db.session.add(agent)
    _audit("CREATE_EDGE_AGENT", f"Created edge agent '{name}'")
    db.session.commit()

    return jsonify({"edge_agent": agent.to_dict(), "api_key": raw_key}), 201


@api_bp.delete("/edge-agents/<int:agent_id>")
@jwt_required()
def delete_edge_agent(agent_id: int):
    agent = EdgeAgent.query.filter_by(id=agent_id, organization_id=_org_id()).first()
    if not agent:
        return jsonify({"error": "Edge agent not found"}), 404
    db.session.delete(agent)
    _audit("DELETE_EDGE_AGENT", f"Deleted edge agent #{agent_id}")
    db.session.commit()
    return jsonify({"deleted": True})


@api_bp.post("/edge-agents/<int:agent_id>/replace")
@jwt_required()
def replace_edge_agent(agent_id: int):
    """This box takes over from an old one at the same site (new shop PC, or CamTrack reinstalled): it gets the old
    box's cameras, and the old box is removed so its key stops working and nobody is told it is offline."""
    old_id = (request.get_json(silent=True) or {}).get("old_agent_id")
    if isinstance(old_id, bool) or not isinstance(old_id, int):
        return jsonify({"error": "old_agent_id is required", "reason_code": "MISSING_INPUT"}), 400
    mine = {a.id: a for a in EdgeAgent.query.filter(EdgeAgent.organization_id == _org_id(), EdgeAgent.id.in_([agent_id, old_id]))}
    new, old = mine.get(agent_id), mine.get(old_id)
    if new is None or old is None:
        return jsonify({"error": "Edge agent not found"}), 404
    if new is old or new.site_id is None or new.site_id != old.site_id:
        return jsonify({"error": "Both boxes must be at the same site.", "reason_code": "DIFFERENT_SITE"}), 409
    offline_after = int(current_app.config.get("CAMERA_OFFLINE_SECONDS", 90))
    if not new.is_online(offline_after):
        return jsonify({"error": "The new box is not connected. Check its power and internet.", "reason_code": "AGENT_OFFLINE"}), 409
    if old.is_online(offline_after):
        return jsonify({"error": "The old box is still connected, so its cameras were not moved.", "reason_code": "OLD_BOX_ONLINE"}), 409
    moved = Camera.query.filter_by(organization_id=_org_id(), edge_agent_id=old.id).update({"edge_agent_id": new.id})
    db.session.delete(old)
    _audit("REPLACE_EDGE_AGENT", f"Edge agent #{agent_id} replaced #{old_id}; {moved} camera(s) moved")
    db.session.commit()
    return jsonify({"moved": moved, "edge_agent": new.to_dict()})


@api_bp.get("/settings/alerts")
@jwt_required()
def get_alert_settings():
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    channels = AlertChannel.query.filter_by(organization_id=org_id).all()
    return jsonify(
        {
            "organization": org.to_dict() if org else None,
            "alert_channels": [c.to_dict() for c in channels],
        }
    )


@api_bp.put("/settings/alerts")
@jwt_required()
def save_alert_settings():
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    from backend.app.alerts import SEVERITY_RANK

    if str(get_jwt().get("role") or "owner") not in ("owner", "manager"):
        return jsonify({"error": "Only the owner or a manager can change alerts"}), 403
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    org = db.session.get(Organization, org_id)

    def hour(key: str, allow_none: bool = True):
        value = payload.get(key)
        if value in (None, "") and allow_none:
            return None, None
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 23:
            return None, f"{key} must be an hour from 0 to 23"
        return value, None

    if org:
        for key in ("quiet_hours_start", "quiet_hours_end", "report_hour"):
            if key in payload:
                value, err = hour(key)
                if err:
                    return jsonify({"error": err}), 400
                setattr(org, key, value)
        if "timezone" in payload:
            try:
                org.timezone = ZoneInfo(str(payload["timezone"])).key
            except (ZoneInfoNotFoundError, ValueError):
                return jsonify({"error": "Unknown time zone (use a name like Asia/Kolkata)"}), 400
        if "quiet_hours_allow_high" in payload:
            org.quiet_hours_allow_high = bool(payload["quiet_hours_allow_high"])
        if "privacy_blur_default" in payload:
            org.privacy_blur_default = bool(payload["privacy_blur_default"])
        if "opening_hours" in payload:
            oh = payload["opening_hours"] or {}
            if oh:
                try:
                    days = sorted({int(d) for d in (oh.get("days") or [])})
                    start, end = str(oh.get("start") or ""), str(oh.get("end") or "")
                    if not days or any(d < 0 or d > 6 for d in days) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start) \
                            or not re.fullmatch(r"([01]\d|2[0-4]):[0-5]\d", end) or start == end:
                        raise ValueError
                except (TypeError, ValueError, AttributeError):
                    return jsonify({"error": "Opening hours need days (0 = Monday) and start/end times as HH:MM"}), 400
                oh = {"days": days, "start": start, "end": end}
            org.opening_hours = oh or None

    ch = None
    if any(k in payload for k in ("chat_id", "bot_token", "min_severity", "enabled")):
        if "min_severity" in payload and payload["min_severity"] not in SEVERITY_RANK:
            return jsonify({"error": "min_severity must be low, medium, high or critical"}), 400
        ch = AlertChannel.query.filter_by(organization_id=org_id, type="telegram").first()
        if not ch:
            ch = AlertChannel(organization_id=org_id, type="telegram", config_json={})
            db.session.add(ch)
        cfg = dict(ch.config_json or {})
        if "chat_id" in payload:
            cfg["chat_id"] = str(payload["chat_id"] or "").strip()[:64]
        if payload.get("bot_token"):
            token = str(payload["bot_token"]).strip()
            if not re.fullmatch(r"\d{3,20}:[A-Za-z0-9_-]{20,100}", token):
                return jsonify({"error": "That does not look like a Telegram bot token (numbers:letters from BotFather)"}), 400
            cfg["bot_token_encrypted"] = encrypt_secret(token, current_app.config["FERNET_KEY"])
        ch.config_json = cfg
        if "min_severity" in payload:
            ch.min_severity = payload["min_severity"]
        if "enabled" in payload:
            ch.enabled = bool(payload["enabled"])

    _audit("UPDATE_ALERT_SETTINGS", "Updated alert settings")
    db.session.commit()
    return jsonify({"organization": org.to_dict() if org else None, "channel": ch.to_dict() if ch else None})


@api_bp.post("/settings/alerts/web-push")
@jwt_required()
def subscribe_web_push():
    """Older path for adding a browser; same as POST /api/push/subscriptions."""
    from backend.app.alert_routes import add_push_subscription

    return add_push_subscription.__wrapped__()


@api_bp.delete("/settings/alerts/web-push")
@jwt_required()
def unsubscribe_web_push():
    """Turn browser alerts off for the shop (every browser)."""
    org_id = _org_id()
    ch = AlertChannel.query.filter_by(organization_id=org_id, type="web_push").first()
    if ch:
        ch.enabled = False
        _audit("UNSUBSCRIBE_WEB_PUSH", "Disabled Web Push notifications")
        db.session.commit()
    return jsonify({"subscribed": False})


@api_bp.post("/settings/alerts/test-telegram")
@jwt_required()
def test_telegram_alert():
    """Send a test Telegram message with the saved bot token and chat id, through the alert log."""
    from backend.app.alert_routes import test_channel

    ch = AlertChannel.query.filter_by(organization_id=_org_id(), type="telegram", enabled=True).first()
    cfg = (ch.config_json or {}) if ch else {}
    if not ch or not str(cfg.get("chat_id") or "").strip() or not cfg.get("bot_token_encrypted"):
        return jsonify({"sent": False, "detail": "Save an enabled Telegram Bot Token and Chat ID first."}), 400
    resp, status = test_channel.__wrapped__(ch.id)
    body = resp.get_json()
    if "delivery" not in body:
        return jsonify({"sent": False, "detail": body.get("error")}), status
    d = body["delivery"]
    return jsonify({"sent": body["sent"], "detail": d.get("error"), "send_ms": d.get("send_ms"),
                    "delivery": d}), status


@api_bp.get("/audit-logs")
@jwt_required()
def list_audit_logs():
    """Who changed what, newest first. ?before_id= pages back, ?action= filters (Phase 12 audit log screen)."""
    limit = int_arg("limit", 50, 1, 200)
    before_id = id_arg("before_id")
    q = AuditLog.query.filter_by(organization_id=_org_id())
    if before_id:
        q = q.filter(AuditLog.id < before_id)
    if request.args.get("action"):
        q = q.filter(AuditLog.action == request.args["action"].strip().upper()[:64])
    logs = q.order_by(AuditLog.id.desc()).limit(limit + 1).all()
    more = len(logs) > limit
    logs = logs[:limit]
    names = {u.id: u.name or u.email for u in User.query.filter_by(organization_id=_org_id()).all()}
    rows = [{**l.to_dict(), "who": names.get(l.user_id, "CamTrack" if l.user_id is None else f"user #{l.user_id}")}
            for l in logs]
    actions = [a for (a,) in db.session.query(AuditLog.action).filter_by(organization_id=_org_id()).distinct()]
    return jsonify({"audit_logs": rows, "next_before_id": logs[-1].id if more else None,
                    "actions": sorted(actions)})


@api_bp.post("/vision/colibri-verify")
@jwt_required()
def vision_colibri_verify():
    """Verify an alert snapshot or live camera frame using optional local Colibri VLM (`coli serve`)."""
    import base64

    p = request.get_json(silent=True) or {}
    question = str(p.get("question") or "Check this CCTV frame for safety, PPE, fire, or theft issues.")
    image_b64 = p.get("image_base64")
    if image_b64:
        try:
            img_bytes = base64.b64decode(image_b64)
        except Exception:
            return jsonify({"error": "Invalid base64 image"}), 400
    elif p.get("camera_id"):
        cam = Camera.query.filter_by(id=int(p["camera_id"]), organization_id=_org_id()).first()
        if not cam:
            return jsonify({"error": "Camera not found"}), 404
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=6.0)
        if not res.success or frame is None:
            return jsonify({"error": "Could not capture camera snapshot"}), 502
        img_bytes = encode_jpeg(frame)
    else:
        return jsonify({"error": "Provide image_base64 or camera_id"}), 400

    return jsonify(verify_snapshot_with_colibri(img_bytes, question=question))


@api_bp.post("/vision/colibri-copilot")
@jwt_required()
def vision_colibri_copilot():
    p = request.get_json(silent=True) or {}
    question = str(p.get("question") or "Summarize today's alerts.")
    language = str(p.get("language") or "en")
    events_count = Event.query.filter_by(organization_id=_org_id()).count()
    cams_total = Camera.query.filter_by(organization_id=_org_id()).count()
    context_summary = f"Cameras: {cams_total}, Total Events: {events_count}."
    return jsonify(ask_colibri_copilot(question, context_summary, language=language))


@api_bp.patch("/org/cloud-ai-opt-in")
@jwt_required()
def set_cloud_ai_opt_in():
    if (get_jwt().get("role") or "owner") != "owner":
        return jsonify({"error": "Only organization owner can change Cloud AI opt-in"}), 403
    p = request.get_json(silent=True) or {}
    enabled = bool(p.get("cloud_ai_opt_in", False))
    org = db.session.get(Organization, _org_id())
    if not org:
        return jsonify({"error": "Organization not found"}), 404
    org.cloud_ai_opt_in = enabled
    _audit("cloud_ai_opt_in_updated", f"cloud_ai_opt_in={enabled}")
    db.session.commit()
    return jsonify({"organization_id": org.id, "cloud_ai_opt_in": org.cloud_ai_opt_in})


@api_bp.post("/vision/gemini-analyze")
@jwt_required()
def vision_gemini_analyze():
    """Analyze a live camera frame or uploaded base64 JPEG with Gemini AI (opt-in + audit-logged)."""
    import base64

    p = request.get_json(silent=True) or {}
    blocked = require_cloud_ai_opt_in(f"gemini-analyze camera_id={p.get('camera_id')} vertical={p.get('vertical', 'general')}")
    if blocked is not None:
        return blocked
    question = str(p.get("question") or "Describe people, objects, safety hazards, or issues in this CCTV frame.")
    vertical = str(p.get("vertical") or "general")
    image_b64 = p.get("image_base64")
    if image_b64:
        try:
            img_bytes = base64.b64decode(image_b64)
        except Exception:
            return jsonify({"error": "Invalid base64 image"}), 400
    elif p.get("camera_id"):
        cam = Camera.query.filter_by(id=int(p["camera_id"]), organization_id=_org_id()).first()
        if not cam:
            return jsonify({"error": "Camera not found"}), 404
        rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        frame, res = grab_snapshot(rtsp_url, timeout_seconds=6.0)
        if not res.success or frame is None:
            return jsonify({"error": "Could not capture camera snapshot"}), 502
        img_bytes = encode_jpeg(frame)
    else:
        return jsonify({"error": "Provide image_base64 or camera_id"}), 400

    return jsonify(analyze_cctv_frame_with_gemini(img_bytes, question=question, vertical=vertical))


@api_bp.post("/vision/gemini-copilot")
@jwt_required()
def vision_gemini_copilot():
    blocked = require_cloud_ai_opt_in("gemini-copilot")
    if blocked is not None:
        return blocked
    p = request.get_json(silent=True) or {}
    question = str(p.get("question") or "Summarize today's camera status and alerts.")
    language = str(p.get("language") or "en")
    events_count = Event.query.filter_by(organization_id=_org_id()).count()
    cams_total = Camera.query.filter_by(organization_id=_org_id()).count()
    cams_online = Camera.query.filter_by(organization_id=_org_id(), status="online").count()
    summary = f"Cameras Online: {cams_online}/{cams_total}, Total Events Logged: {events_count}."
    return jsonify(ask_gemini_copilot(question, summary, language=language))


@api_bp.post("/vision/pta-analyze")
@jwt_required()
def vision_pta_analyze():
    """Analyze People + Things + Actions and generate a requirement-matched Business Owner Report."""
    p = request.get_json(silent=True) or {}
    detections = list(p.get("detections") or [])
    actions = list(p.get("actions") or [])
    ocr_text = str(p.get("ocr_text") or "")
    business_type = str(p.get("business_type") or "retail")
    requirement = str(p.get("owner_requirement") or "Monitor staff, customers, objects, and safety risks")
    language = str(p.get("language") or "en")
    use_gemini = bool(p.get("use_gemini", False))
    if use_gemini:
        blocked = require_cloud_ai_opt_in(f"pta-analyze business_type={business_type}")
        if blocked is not None:
            return blocked

    frame = None
    b64 = p.get("image_b64") or p.get("frame_b64")
    if b64:
        import base64
        import numpy as np
        raw = base64.b64decode(str(b64).split(",")[-1])
        frame = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)

    pta = analyze_people_things_actions(frame, detections, actions_observed=actions, ocr_text=ocr_text)
    report = build_owner_requirement_report(business_type, requirement, pta, language=language, use_gemini=use_gemini)
    return jsonify(report)
