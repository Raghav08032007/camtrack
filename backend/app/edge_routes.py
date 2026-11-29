"""Edge-agent API endpoints authenticated via X-API-Key."""

from datetime import datetime, timezone
import hashlib
import json
import logging
from typing import Any, Optional
from urllib import request as urlrequest
import uuid

from flask import Blueprint, current_app, jsonify, request

from backend.app.extensions import db
from backend.app.models import AlertChannel, Camera, EdgeAgent, Event, Organization, Zone
from edge_core.crypto import decrypt_secret

edge_bp = Blueprint("edge", __name__, url_prefix="/api/edge")
logger = logging.getLogger(__name__)

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _authenticate_agent() -> Optional[EdgeAgent]:
    raw_key = request.headers.get("X-API-Key") or ""
    if not raw_key:
        auth = request.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            raw_key = auth[7:].strip()
    if not raw_key:
        return None
    return EdgeAgent.query.filter_by(api_key_hash=hash_api_key(raw_key)).first()


def _in_quiet_hours(org: Optional[Organization], now_utc: datetime) -> bool:
    if not org or org.quiet_hours_start is None or org.quiet_hours_end is None:
        return False
    # Simple hour check (UTC; production can offset by site timezone)
    h = now_utc.hour
    s, e = org.quiet_hours_start, org.quiet_hours_end
    if s <= e:
        return s <= h < e
    return h >= s or h < e


def _send_telegram_alert(org_id: int, event: Event, snapshot_bytes: Optional[bytes]) -> None:
    """Send Telegram Bot API photo/message if channel enabled, severity meets threshold, and not quiet hours."""
    org = db.session.get(Organization, org_id)
    if _in_quiet_hours(org, _utcnow()):
        return

    channels = AlertChannel.query.filter_by(organization_id=org_id, type="telegram", enabled=True).all()
    if not channels:
        return

    fernet_key = current_app.config.get("FERNET_KEY", "")
    evt_rank = SEVERITY_RANK.get(event.severity, 2)

    for ch in channels:
        min_rank = SEVERITY_RANK.get(ch.min_severity, 2)
        if evt_rank < min_rank:
            continue
        cfg = ch.config_json or {}
        chat_id = cfg.get("chat_id")
        enc_tok = cfg.get("bot_token_encrypted")
        if not chat_id or not enc_tok or not fernet_key:
            continue
        try:
            token = decrypt_secret(enc_tok, fernet_key)
            cam_name = event.camera.name if event.camera else f"Camera #{event.camera_id}"
            caption = f"[{event.severity.upper()}] {cam_name}: {event.type} at {event.occurred_at.isoformat()}Z"

            if snapshot_bytes:
                boundary = f"----CamTrack{uuid.uuid4().hex}"
                parts = [
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode(),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n".encode(),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".encode()
                    + snapshot_bytes
                    + b"\r\n",
                    f"--{boundary}--\r\n".encode(),
                ]
                body = b"".join(parts)
                req = urlrequest.Request(
                    f"https://api.telegram.org/bot{token}/sendPhoto",
                    data=body,
                    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                    method="POST",
                )
            else:
                body = json.dumps({"chat_id": chat_id, "text": caption}).encode("utf-8")
                req = urlrequest.Request(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            urlrequest.urlopen(req, timeout=4.0)
        except Exception as exc:
            logger.warning("Telegram alert failed for org_id=%s: %s", org_id, exc)


@edge_bp.get("/config")
def get_edge_config():
    """Return cameras (with decrypted RTSP URLs) and zones assigned to this edge agent's org."""
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401

    fernet_key = current_app.config.get("FERNET_KEY", "")
    query = Camera.query.filter_by(organization_id=agent.organization_id)
    if agent.site_id is not None:
        query = query.filter_by(site_id=agent.site_id)
    cameras = query.all()

    cam_configs: list[dict[str, Any]] = []
    for cam in cameras:
        zones = Zone.query.filter_by(camera_id=cam.id, organization_id=agent.organization_id).all()
        cam_configs.append(
            {
                "id": cam.id,
                "name": cam.name,
                "rtsp_url": decrypt_secret(cam.rtsp_url_encrypted, fernet_key),
                "zones": [z.to_dict() for z in zones],
            }
        )

    return jsonify({"agent": agent.to_dict(), "cameras": cam_configs})


@edge_bp.post("/heartbeat")
def edge_heartbeat():
    """Receive 30-second heartbeat from edge agent with per-camera FPS and error counts."""
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401

    payload = request.get_json(silent=True) or {}
    now = _utcnow()
    agent.last_heartbeat_at = now

    for cam_stat in payload.get("cameras", []):
        cam_id = cam_stat.get("camera_id")
        cam = Camera.query.filter_by(id=cam_id, organization_id=agent.organization_id).first()
        if not cam:
            continue
        cam.status = cam_stat.get("status", "online")
        if cam.status == "online":
            cam.last_seen_at = now
        if cam_stat.get("fps") is not None:
            cam.fps = float(cam_stat["fps"])
        if cam_stat.get("resolution"):
            cam.resolution = str(cam_stat["resolution"])

    db.session.commit()
    return jsonify({"ok": True, "received_at": now.isoformat() + "Z"})


@edge_bp.post("/events")
def ingest_edge_event():
    """Ingest event metadata + multipart snapshot & 15s clip from edge agent."""
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401

    if request.content_type and "multipart/form-data" in request.content_type:
        raw_meta = request.form.get("payload") or "{}"
        data = json.loads(raw_meta)
        snap_file = request.files.get("snapshot")
        clip_file = request.files.get("clip")
    else:
        data = request.get_json(silent=True) or {}
        snap_file = None
        clip_file = None

    camera_id = data.get("camera_id")
    cam = Camera.query.filter_by(id=camera_id, organization_id=agent.organization_id).first()
    if not cam:
        return jsonify({"error": "Camera not found in organization"}), 404

    storage = current_app.config["STORAGE"]
    event_uid = uuid.uuid4().hex

    snap_bytes: Optional[bytes] = None
    snapshot_path: Optional[str] = None
    if snap_file:
        snap_bytes = snap_file.read()
        snapshot_path = storage.save_bytes(f"org_{agent.organization_id}/snapshots/{event_uid}.jpg", snap_bytes)

    clip_path: Optional[str] = None
    if clip_file:
        clip_bytes = clip_file.read()
        clip_path = storage.save_bytes(f"org_{agent.organization_id}/clips/{event_uid}.mp4", clip_bytes)

    cam.status = "online"
    cam.last_seen_at = _utcnow()

    evt = Event(
        organization_id=agent.organization_id,
        camera_id=cam.id,
        type=str(data.get("type") or "intrusion"),
        severity=str(data.get("severity") or "medium"),
        occurred_at=_utcnow(),
        snapshot_path=snapshot_path,
        clip_path=clip_path,
        meta_json=data.get("meta_json") or {},
    )
    db.session.add(evt)
    db.session.commit()

    _send_telegram_alert(agent.organization_id, evt, snap_bytes)
    return jsonify({"event": evt.to_dict()}), 201


@edge_bp.post("/clearcam-ingest")
def ingest_clearcam_event():
    """Phase 1: Bridge endpoint for standalone ClearCam / Frigate / Viseron edge nodes with optional E2EE."""
    import base64
    from edge_core.crypto import encrypt_secret, mask_rtsp_url

    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid edge API key"}), 401

    p = request.get_json(silent=True) or {}
    source = str(p.get("source") or "clearcam")
    cam_name = str(p.get("camera_name") or "ClearCam Node").strip()
    cam = Camera.query.filter_by(organization_id=agent.organization_id, name=cam_name).first()
    if not cam:
        dummy_url = f"rtsp://edge.local/{cam_name.lower().replace(' ', '_')}"
        cam = Camera(
            organization_id=agent.organization_id,
            site_id=agent.site_id,
            edge_agent_id=agent.id,
            name=cam_name,
            rtsp_url_encrypted=encrypt_secret(dummy_url, current_app.config["FERNET_KEY"]),
            rtsp_url_masked=mask_rtsp_url(dummy_url),
            status="online",
        )
        db.session.add(cam)
        db.session.flush()

    storage = current_app.config["STORAGE"]
    event_uid = uuid.uuid4().hex
    encrypt_media = bool(p.get("encrypt", True))
    fernet_key = current_app.config["FERNET_KEY"]

    snapshot_path = None
    if p.get("snapshot_base64"):
        raw_snap = base64.b64decode(p["snapshot_base64"])
        if encrypt_media:
            snapshot_path = storage.save_encrypted_bytes(f"org_{agent.organization_id}/e2ee/{event_uid}.jpg.enc", raw_snap, fernet_key)
        else:
            snapshot_path = storage.save_bytes(f"org_{agent.organization_id}/snapshots/{event_uid}.jpg", raw_snap)

    clip_path = None
    if p.get("clip_base64"):
        raw_clip = base64.b64decode(p["clip_base64"])
        if encrypt_media:
            clip_path = storage.save_encrypted_bytes(f"org_{agent.organization_id}/e2ee/{event_uid}.mp4.enc", raw_clip, fernet_key)
        else:
            clip_path = storage.save_bytes(f"org_{agent.organization_id}/clips/{event_uid}.mp4", raw_clip)

    cam.status = "online"
    cam.last_seen_at = _utcnow()

    meta = dict(p.get("meta_json") or {})
    meta["bridge_source"] = source
    meta["e2ee_encrypted"] = encrypt_media
    if p.get("vlm_summary"):
        meta["vlm_summary"] = str(p["vlm_summary"])

    evt = Event(
        organization_id=agent.organization_id,
        camera_id=cam.id,
        type=str(p.get("label") or p.get("type") or "person"),
        severity=str(p.get("severity") or "medium"),
        occurred_at=_utcnow(),
        snapshot_path=snapshot_path,
        clip_path=clip_path,
        meta_json=meta,
    )
    db.session.add(evt)
    db.session.commit()
    return jsonify({"event": evt.to_dict(), "bridge_source": source, "e2ee": encrypt_media}), 201
