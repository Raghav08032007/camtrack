"""Edge-agent API endpoints authenticated via X-API-Key."""

from datetime import datetime, timezone, timedelta
import hashlib
import json
import logging
import math
import secrets
import time
from typing import Any, Optional
import uuid

from flask import Blueprint, current_app, jsonify, request

from backend.app.extensions import db
from backend.app.camera_status import set_camera_status
from edge_core.ledger import LEDGER_RE, clean_ranges
from sqlalchemy.exc import IntegrityError
from backend.app.operational_logic import FLOW_TYPES, validate_flow, evaluate_rules
from backend.app import alerts as alert_engine
from backend.app.models import AuditLog, Camera, EdgeAgent, EdgeCommand, Event, Organization, PairingCode, Site, Zone
from edge_core.crypto import decrypt_secret, encrypt_secret, mask_rtsp_url
from edge_core.health import HEALTH_FIXES

edge_bp = Blueprint("edge", __name__, url_prefix="/api/edge")
logger = logging.getLogger(__name__)
_PAIR_ATTEMPTS: dict[str, list[float]] = {}
_PAIR_MAX_PER_WINDOW = 10
_PAIR_WINDOW_SECONDS = 300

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


def _agent_cameras(agent: EdgeAgent) -> list[Camera]:
    """The cameras this agent runs: its site's cameras, minus any another agent runs (see camera_agent)."""
    query = Camera.query.filter_by(organization_id=agent.organization_id)
    if agent.site_id is not None:
        query = query.filter_by(site_id=agent.site_id)
    cams = query.order_by(Camera.id).all()
    others = EdgeAgent.query.filter(EdgeAgent.organization_id == agent.organization_id, EdgeAgent.id != agent.id,
                                    EdgeAgent.site_id == agent.site_id).count()
    if not others:
        return [c for c in cams if c.edge_agent_id in (None, agent.id)]
    return [c for c in cams if (camera_agent(c) or agent).id == agent.id]


def camera_agent(cam: Camera) -> Optional[EdgeAgent]:
    """The edge agent that runs this camera: the one it was added through, else the agent of its site
    (cameras added by typing a stream URL have no agent recorded, but their site's agent runs them)."""
    if cam.edge_agent_id:
        return db.session.get(EdgeAgent, cam.edge_agent_id)
    candidates = EdgeAgent.query.filter_by(organization_id=cam.organization_id).all()
    at_site = [a for a in candidates if a.site_id == cam.site_id] or [a for a in candidates if a.site_id is None]
    if not at_site:
        return None
    return max(at_site, key=lambda a: (a.last_heartbeat_at is not None, a.last_heartbeat_at or datetime.min))


def _config_rev(agent: EdgeAgent, cameras: Optional[list[Camera]] = None) -> str:
    """Short fingerprint of what /config sends this agent. The agent sees it on every command poll
    (every few seconds) and reloads its cameras as soon as it changes. Built from stored values only:
    camera URLs stay encrypted here."""
    cameras = _agent_cameras(agent) if cameras is None else cameras
    ids = [c.id for c in cameras]
    zones = (Zone.query.filter(Zone.camera_id.in_(ids), Zone.organization_id == agent.organization_id).order_by(Zone.id).all()
             if ids else [])
    material = json.dumps(
        {"cameras": [[c.id, c.name, c.rtsp_url_encrypted, c.source_kind, c.mac_address, c.onvif_id,
                      bool(c.recording_enabled)] for c in cameras],
         "zones": [z.to_dict() for z in zones], "policy": _recording_policy(agent), "blur": _privacy_blur(agent)},
        sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


@edge_bp.get("/config")
def get_edge_config():
    """Return cameras (with decrypted RTSP URLs) and zones assigned to this edge agent's org."""
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401

    fernet_key = current_app.config.get("FERNET_KEY", "")
    cameras = _agent_cameras(agent)

    cam_configs: list[dict[str, Any]] = []
    for cam in cameras:
        zones = Zone.query.filter_by(camera_id=cam.id, organization_id=agent.organization_id).all()
        cam_configs.append(
            {
                "id": cam.id,
                "name": cam.name,
                "rtsp_url": decrypt_secret(cam.rtsp_url_encrypted, fernet_key),
                "source_kind": cam.source_kind,
                "mac_address": cam.mac_address,
                "onvif_id": cam.onvif_id,
                "zones": [z.to_dict() for z in zones],
                "recording_enabled": bool(cam.recording_enabled),
            }
        )

    org = db.session.get(Organization, agent.organization_id)
    return jsonify({"agent": agent.to_dict(), "cameras": cam_configs, "config_rev": _config_rev(agent, cameras),
                    "recording_policy": _recording_policy(agent), "privacy_blur": _privacy_blur(agent),
                    "plate_reading": bool(org and org.plate_reading_enabled)})


def _privacy_blur(agent: EdgeAgent) -> bool:
    """The shop's face-blur setting: the agent blurs faces in what it sends off the PC (alerts, clips, live)."""
    org = db.session.get(Organization, agent.organization_id)
    return bool(org is None or org.privacy_blur_default)


def _recording_policy(agent: EdgeAgent) -> dict[str, Any]:
    """The organisation's footage retention (days) and storage cap (GB), applied by the edge agent."""
    org = db.session.get(Organization, agent.organization_id)
    return {"retention_days": int(getattr(org, "retention_days", 30) or 30),
            "max_gb": float(getattr(org, "max_storage_gb", 50.0) or 50.0)}


CLOCK_TOLERANCE_S = 2.0  # correct event times when the edge clock is off by more than this
CLOCK_RTT_MAX_S = 2.0  # trust a clock offset only if the agent measured it on a round trip shorter than this


def _parse_aware(value: Any) -> Optional[datetime]:
    """ISO time with a zone -> naive UTC; None when missing or malformed."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def clip_extension(data: bytes) -> Optional[str]:
    """Recognise the clip container from its first bytes (WebM/Matroska or MP4)."""
    if data[:4] == b"\x1aE\xdf\xa3":
        return ".webm"
    if data[4:8] == b"ftyp":
        return ".mp4"
    return None


def _delivery_stamp(value: Any) -> tuple[Optional[str], Optional[int]]:
    """(ledger, seq) from an event; malformed stamps are ignored so the alert itself still lands."""
    if not isinstance(value, dict):
        return None, None
    ledger, seq = str(value.get("ledger") or ""), value.get("seq")
    if not LEDGER_RE.fullmatch(ledger) or not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        return None, None
    return ledger, seq


def _clean_recordings(value: dict[str, Any], camera_ids: set[int]) -> Optional[dict[str, Any]]:
    """Recorded ranges per camera from a heartbeat; only this agent's cameras, at most 500 ranges each."""
    out: dict[str, Any] = {}
    try:
        for key, cam in value.items():
            if int(key) not in camera_ids or not isinstance(cam, dict):
                continue
            ranges = []
            for pair in (cam.get("ranges") or [])[:500]:
                a, b = _parse_aware(pair[0]), _parse_aware(pair[1])
                if a is None or b is None or b < a:
                    return None
                ranges.append([a.isoformat() + "Z", b.isoformat() + "Z"])
            oldest = _parse_aware(cam.get("oldest")) if cam.get("oldest") else None
            size = cam.get("bytes", 0)
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                return None
            out[str(int(key))] = {"ranges": ranges, "oldest": oldest.isoformat() + "Z" if oldest else None,
                                  "bytes": size, "status": str(cam.get("status") or "")[:24] or None}
    except (TypeError, ValueError, IndexError):
        return None
    return out


def _clean_delivery(value: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Validate the delivery report in a heartbeat; None if it is malformed."""
    try:
        ledger = str(value.get("ledger") or "")
        if not LEDGER_RE.fullmatch(ledger):
            return None
        out: dict[str, Any] = {"ledger": ledger,
                               "pending_ranges": clean_ranges(value.get("pending_ranges") or []),
                               "rejected_ranges": clean_ranges(value.get("rejected_ranges") or [])}
        for key in ("last_seq", "pending", "rejected_total", "clips_dropped", "snapshots_dropped", "queue_bytes"):
            raw = value.get(key, 0)
            if not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
                return None
            out[key] = raw
        if value.get("oldest_pending_s") is not None:
            out["oldest_pending_s"] = max(0.0, float(value["oldest_pending_s"]))
        return out
    except (TypeError, ValueError):
        return None


def _measured_clock_offset(payload: dict) -> Optional[float]:
    """Clock offset (server minus agent, in seconds) that the agent measured on its last heartbeat round trip, if
    that round trip was short enough to bound the error (an error of at most half the round trip)."""
    offset, rtt = payload.get("clock_offset_s"), payload.get("clock_rtt_s")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (offset, rtt)):
        return None
    if not (math.isfinite(offset) and math.isfinite(rtt)) or not 0 <= rtt <= CLOCK_RTT_MAX_S:
        return None
    if abs(offset) > 20 * 365 * 86400:
        return None
    return round(float(offset), 3)


@edge_bp.post("/heartbeat")
def edge_heartbeat():
    """Receive the edge agent heartbeat (every 30 s, and at once when a camera's status changes) with per-camera FPS and errors."""
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401

    payload = request.get_json(silent=True) or {}
    now = _utcnow()
    if agent.offline_alerted_at is not None:
        site = db.session.get(Site, agent.site_id) if agent.site_id else None
        alert_engine.queue_notice(agent.organization_id, f"{site.name if site else agent.name} is back online.",
                                  respect_quiet_hours=False)
        alert_engine.wake_worker()
        agent.offline_alerted_at = None
    agent.last_heartbeat_at = now
    if payload.get("agent_version"):
        agent.agent_version = str(payload["agent_version"])[:32]
    measured = _measured_clock_offset(payload)
    if measured is not None:
        agent.clock_skew_s = measured
    elif "clock_rtt_s" not in payload:
        # Older agents (and a new agent's first heartbeat) only send their clock reading. A heartbeat held up by
        # a stalled network arrives late and looks like a slow clock; the round-trip offset above avoids that.
        agent_time = _parse_aware(payload.get("agent_time"))
        if agent_time is not None:
            agent.clock_skew_s = round((now - agent_time).total_seconds(), 3)
    report = dict(agent.delivery_json or {})
    if isinstance(payload.get("delivery"), dict):
        delivery = _clean_delivery(payload["delivery"])
        if delivery is not None:
            report.update(delivery)
            report["reported_at"] = now.isoformat() + "Z"
    if isinstance(payload.get("recordings"), dict):
        recordings = _clean_recordings(payload["recordings"], {c.id for c in _agent_cameras(agent)})
        if recordings is not None:
            report["recordings"] = recordings
            report["recordings_reported_at"] = now.isoformat() + "Z"
    if report != (agent.delivery_json or {}):
        agent.delivery_json = report

    health_events: list[Event] = []
    for cam_stat in payload.get("cameras", []):
        cam_id = cam_stat.get("camera_id")
        cam = Camera.query.filter_by(id=cam_id, organization_id=agent.organization_id).first()
        if not cam or (agent.site_id is not None and cam.site_id != agent.site_id):
            continue
        set_camera_status(cam, cam_stat.get("status", "online"), at=now, source="heartbeat")
        if cam.status == "online":
            cam.last_seen_at = now
        if cam_stat.get("fps") is not None:
            cam.fps = float(cam_stat["fps"])
        if cam_stat.get("resolution"):
            cam.resolution = str(cam_stat["resolution"])
        state = cam_stat.get("health_state")
        if state in HEALTH_FIXES:
            previous = cam.health_state
            cam.health_state = state
            cam.health_detail = HEALTH_FIXES[state][:255]
            cam.health_checked_at = now
            if state not in ("ok", "offline") and state != previous:
                health_evt = Event(
                    organization_id=agent.organization_id, camera_id=cam.id, type="camera_health",
                    severity="medium", occurred_at=now,
                    meta_json={"health_state": state, "fix": HEALTH_FIXES[state], "metrics": cam_stat.get("health_metrics") or {}},
                )
                db.session.add(health_evt)
                health_events.append(health_evt)

    if health_events:  # the alert rules decide who hears about it, like any other event
        db.session.flush()
        for health_evt in health_events:
            alert_engine.evaluate_event(health_evt)
        alert_engine.wake_worker()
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
        try:
            data = json.loads(raw_meta)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid payload"}), 400
        snap_file = request.files.get("snapshot")
        clip_file = request.files.get("clip")
    else:
        data = request.get_json(silent=True) or {}
        snap_file = None
        clip_file = None

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid payload"}), 400
    camera_id = data.get("camera_id")
    cam = Camera.query.filter_by(id=camera_id, organization_id=agent.organization_id).first()
    if not cam or (agent.site_id is not None and cam.site_id != agent.site_id):
        return jsonify({"error": "Camera not found in organization or assigned site"}), 404

    kind = str(data.get("type") or "intrusion")
    meta = data.get("meta_json") or {}
    if not isinstance(meta, dict):
        return jsonify({"error": "meta_json must be a JSON object"}), 400
    source_uid = data.get("source_uid")
    observed_at = _utcnow()
    if kind == "ops_watch_alert":
        return jsonify({"error": "Owner watch alerts must be generated by the server"}), 400
    if source_uid is not None:
        try:
            source_uid = str(uuid.UUID(str(source_uid)))
        except ValueError:
            return jsonify({"error": "Invalid event UID"}), 400
        existing = Event.query.filter_by(source_uid=source_uid).first()
        if existing:
            if existing.organization_id != agent.organization_id or existing.camera_id != cam.id:
                return jsonify({"error": "Event UID conflict"}), 409
            return jsonify({"event": existing.to_dict(), "duplicate": True}), 200
    clock_corrected_s = 0.0
    time_from_arrival = False
    if data.get("occurred_at"):
        supplied = _parse_aware(data["occurred_at"])
        if supplied is None:
            return jsonify({"error": "Invalid observation timestamp"}), 400
        observed_at = supplied
        # The edge PC's clock may be wrong (no internet time yet after a power cut, flat CMOS battery).
        # Use the offset measured from its heartbeats; failing that, from this upload's send time.
        sent_at = _parse_aware(data.get("sent_at"))
        if agent.clock_skew_s is not None and abs(agent.clock_skew_s) > CLOCK_TOLERANCE_S:
            clock_corrected_s = float(agent.clock_skew_s)
        elif sent_at is not None and observed_at > _utcnow() + timedelta(seconds=10):
            clock_corrected_s = round((_utcnow() - sent_at).total_seconds(), 3)
        observed_at = observed_at + timedelta(seconds=clock_corrected_s)
        if observed_at > _utcnow() + timedelta(seconds=10):
            # Still in the future: the PC's clock jumped or the offset is wrong. The event is real, so keep it
            # at the time it arrived (marked as such) rather than refuse it and lose it.
            time_from_arrival = True
            observed_at = _utcnow()
    ledger, seq = _delivery_stamp(data.get("delivery"))
    if kind in FLOW_TYPES:
        if not source_uid or not data.get("occurred_at") or not validate_flow(kind, meta):
            return jsonify({"error": "Valid model-backed service observation, UID and timestamp required"}), 400
        zone = Zone.query.filter_by(id=meta.get("zone_id"), camera_id=cam.id, organization_id=agent.organization_id, type="queue").first()
        if not zone:
            return jsonify({"error": "Queue zone not found"}), 400
        if snap_file or clip_file:
            return jsonify({"error": "Service observations accept metadata only"}), 400
    storage = current_app.config["STORAGE"]
    event_uid = uuid.uuid4().hex

    # Evidence is stored encrypted with the server key (*.enc) and decrypted only when the shop's users open it.
    fernet_key = current_app.config.get("FERNET_KEY", "")
    snap_bytes: Optional[bytes] = None
    snapshot_path: Optional[str] = None
    if snap_file:
        snap_bytes = snap_file.read()
        snapshot_path = storage.save_encrypted_bytes(f"org_{agent.organization_id}/snapshots/{event_uid}.jpg.enc",
                                                     snap_bytes, fernet_key)

    clip_path: Optional[str] = None
    if clip_file:
        clip_bytes = clip_file.read()
        ext = clip_extension(clip_bytes)
        if ext:
            clip_path = storage.save_encrypted_bytes(f"org_{agent.organization_id}/clips/{event_uid}{ext}.enc",
                                                     clip_bytes, fernet_key)
        elif clip_bytes:  # keep the alert; only the unreadable clip is left out
            meta = {**meta, "clip_rejected": "not a WebM or MP4 file"}

    if _utcnow() - observed_at <= timedelta(seconds=60):
        set_camera_status(cam, "online", source="event")
        cam.last_seen_at = _utcnow()

    if kind not in FLOW_TYPES:  # Phase 2 latency stamps (flow observations are metadata-only, not alerts)
        received_at = _utcnow()
        latency = dict(meta.get("latency") or {}) if isinstance(meta.get("latency"), dict) else {}
        latency.update({"received_at": received_at.isoformat() + "Z",
                        "upload_delay_s": round((received_at - observed_at).total_seconds(), 3)})
        if clock_corrected_s:
            latency["clock_corrected_s"] = clock_corrected_s
        if time_from_arrival:
            latency["time_from_arrival"] = True
        meta = {**meta, "latency": latency}

    from backend.app import vehicles

    org = db.session.get(Organization, agent.organization_id)
    meta, watch_entry = vehicles.annotate(org, kind, meta)  # drops plate text unless plate reading is on
    evt = Event(
        organization_id=agent.organization_id,
        camera_id=cam.id,
        type=kind,
        severity="low" if kind in FLOW_TYPES else str(data.get("severity") or "medium"),
        occurred_at=observed_at,
        source_uid=source_uid,
        snapshot_path=snapshot_path,
        clip_path=clip_path,
        meta_json=meta,
        agent_ledger=ledger,
        agent_seq=seq,
    )
    db.session.add(evt)
    try:
        db.session.flush()
        alerts = evaluate_rules(evt)
        watch = []
        if watch_entry is not None:  # its own event, so the owner's alert rules decide who hears about it
            watch = [vehicles.watch_event(evt, watch_entry)]
            db.session.add(watch[0])
        db.session.flush()
        queued = 0
        for item in [evt, *watch, *alerts]:  # the rules decide which channels hear about it; sending is done in the background
            queued += sum(1 for d in alert_engine.evaluate_event(item) if d.status == "pending")
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = Event.query.filter_by(source_uid=source_uid, organization_id=agent.organization_id, camera_id=cam.id).first() if source_uid else None
        if existing:
            return jsonify({"event": existing.to_dict(), "duplicate": True}), 200
        raise
    if queued:
        alert_engine.wake_worker()
    return jsonify({"event": evt.to_dict(), "alerts_created": len(alerts)}), 201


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
        from backend.app.billing import limit_reached

        over = limit_reached(agent.organization_id)  # Phase 12: only when billing is enforced
        if over:
            return jsonify(over), 403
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
        ext = clip_extension(raw_clip) or ".mp4"
        if encrypt_media:
            clip_path = storage.save_encrypted_bytes(f"org_{agent.organization_id}/e2ee/{event_uid}{ext}.enc", raw_clip, fernet_key)
        else:
            clip_path = storage.save_bytes(f"org_{agent.organization_id}/clips/{event_uid}{ext}", raw_clip)

    set_camera_status(cam, "online", source="clearcam")
    cam.last_seen_at = _utcnow()

    meta = dict(p.get("meta_json") or {})
    meta["bridge_source"] = source
    meta["encrypted_at_rest"] = encrypt_media  # server-held key: not end-to-end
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
    return jsonify({"event": evt.to_dict(), "bridge_source": source, "encrypted_at_rest": encrypt_media, "end_to_end": False}), 201


@edge_bp.post("/pair")
def pair_edge_agent():
    """Exchange a single-use 6-char pairing code for a revocable per-site edge API key."""
    ip = (request.remote_addr or "unknown").strip()
    now_mono = time.monotonic()
    recent = [t for t in _PAIR_ATTEMPTS.get(ip, []) if now_mono - t < _PAIR_WINDOW_SECONDS]
    if len(recent) >= int(current_app.config.get("PAIR_MAX_PER_WINDOW", _PAIR_MAX_PER_WINDOW)):
        _PAIR_ATTEMPTS[ip] = recent
        return (
            jsonify(
                {
                    "error": "Too many pairing attempts. Wait 5 minutes before trying again.",
                    "error_code": "RATE_LIMITED",
                }
            ),
            429,
        )
    recent.append(now_mono)
    _PAIR_ATTEMPTS[ip] = recent

    payload = request.get_json(silent=True) or {}
    raw_code = str(payload.get("code") or "").strip().upper().replace("-", "").replace(" ", "")
    agent_name = str(payload.get("agent_name") or "Site Edge Box").strip()[:120] or "Site Edge Box"

    if len(raw_code) != 6 or not raw_code.isalnum():
        return (
            jsonify(
                {
                    "error": "Enter the 6-character pairing code shown in CamTrack.",
                    "error_code": "INVALID_FORMAT",
                }
            ),
            400,
        )

    record = PairingCode.query.filter_by(code_hash=hash_api_key(raw_code)).first()
    if record is None:
        return (
            jsonify(
                {
                    "error": "Pairing code not recognized. Double-check the 6 characters or generate a new code.",
                    "error_code": "INVALID_CODE",
                }
            ),
            401,
        )
    if record.used_at is not None:
        return (
            jsonify(
                {
                    "error": "This pairing code has already been used. Generate a new code for another device.",
                    "error_code": "CODE_ALREADY_USED",
                }
            ),
            410,
        )
    if record.expires_at < _utcnow():
        return (
            jsonify(
                {
                    "error": "This pairing code expired (codes last 15 minutes). Generate a new code and try again.",
                    "error_code": "CODE_EXPIRED",
                }
            ),
            410,
        )

    # A box pairing again for the same shop (setup run twice, an update) shows the key it already has. It stays the
    # same box: a new record would leave its cameras with the old one, and nothing would run them.
    raw_key = str(request.headers.get("X-API-Key") or "")
    agent = EdgeAgent.query.filter_by(api_key_hash=hash_api_key(raw_key), organization_id=record.organization_id,
                                      site_id=record.site_id).first() if raw_key else None
    if agent is None:
        raw_key = f"ct_{secrets.token_urlsafe(32)}"
        agent = EdgeAgent(
            organization_id=record.organization_id,
            site_id=record.site_id,
            name=agent_name,
            api_key_hash=hash_api_key(raw_key),
        )
        db.session.add(agent)
        db.session.flush()
    record.used_at = _utcnow()
    record.edge_agent_id = agent.id
    db.session.commit()

    return (
        jsonify(
            {
                "agent_id": agent.id,
                "agent_name": agent.name,
                "site_id": agent.site_id,
                "organization_id": agent.organization_id,
                "api_key": raw_key,
            }
        ),
        201,
    )


# --- Edge command channel (agent side; outbound polling only) ---
COMMAND_PICKUP_SECONDS = 120


def _expire_stale_commands(agent_id: int) -> None:
    cutoff = _utcnow() - timedelta(seconds=COMMAND_PICKUP_SECONDS)
    stale = EdgeCommand.query.filter(EdgeCommand.edge_agent_id == agent_id, EdgeCommand.status == "pending",
                                     EdgeCommand.created_at < cutoff).all()
    for cmd in stale:
        cmd.status = "expired"
        cmd.payload_encrypted = None
        cmd.result_json = {"ok": False, "reason_code": "AGENT_OFFLINE",
                           "fix": "The CamTrack box did not pick up this request. Check it is switched on and online."}
        cmd.completed_at = _utcnow()


@edge_bp.get("/commands")
def poll_edge_commands():
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401
    agent.last_heartbeat_at = _utcnow()
    _expire_stale_commands(agent.id)
    fernet_key = current_app.config.get("FERNET_KEY", "")
    pending = EdgeCommand.query.filter_by(edge_agent_id=agent.id, status="pending").order_by(EdgeCommand.id).limit(5).all()
    out = []
    for cmd in pending:
        cmd.status = "running"
        cmd.picked_at = _utcnow()
        payload = json.loads(decrypt_secret(cmd.payload_encrypted, fernet_key)) if cmd.payload_encrypted else {}
        out.append({"id": cmd.id, "kind": cmd.kind, "payload": payload})
    db.session.commit()
    from backend.app.live_view import hub

    own = [c.id for c in _agent_cameras(agent)]
    return jsonify({"commands": out, "config_rev": _config_rev(agent), "live_cameras": hub().wanted(own)})


@edge_bp.post("/commands/<int:command_id>/result")
def submit_edge_command_result(command_id: int):
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401
    cmd = EdgeCommand.query.filter_by(id=command_id, edge_agent_id=agent.id).first()
    if not cmd:
        return jsonify({"error": "Command not found"}), 404
    if cmd.status not in ("running", "pending"):
        return jsonify({"error": "Command already finished", "status": cmd.status}), 409
    body = request.get_json(silent=True) or {}
    result = body.get("result") or {}
    if not isinstance(result, dict):
        return jsonify({"error": "result must be an object"}), 400
    result.pop("rtsp_url", None)  # never stored in clear
    if cmd.kind == "export_recording":  # keep the request and the segments the server stored
        result = {**result, "request": (cmd.result_json or {}).get("request"),
                  "segments": (cmd.result_json or {}).get("segments") or []}
    secret = body.get("rtsp_url")
    if secret:
        cmd.result_secret_encrypted = encrypt_secret(str(secret), current_app.config.get("FERNET_KEY", ""))
        result["rtsp_url_masked"] = mask_rtsp_url(str(secret))
    cmd.result_json = result
    cmd.status = "done" if body.get("ok", result.get("ok", True)) else "failed"
    cmd.payload_encrypted = None  # credentials no longer needed
    cmd.completed_at = _utcnow()
    db.session.commit()
    return jsonify({"ok": True, "status": cmd.status})


EXPORT_KEEP_HOURS = 24


@edge_bp.post("/recordings")
def upload_recording_segment():
    """The edge agent sends one recorded segment the owner asked for (an export_recording request).

    Only the asked-for camera and time range are accepted. Exports are deleted after 24 hours.
    """
    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401
    try:
        command_id = int(request.form.get("command_id") or 0)
    except ValueError:
        return jsonify({"error": "command_id must be a number"}), 400
    cmd = EdgeCommand.query.filter_by(id=command_id, edge_agent_id=agent.id, kind="export_recording").first()
    if not cmd or cmd.status != "running":
        return jsonify({"error": "No open footage request with that id"}), 404
    wanted = cmd.result_json.get("request") if isinstance(cmd.result_json, dict) else None
    if not isinstance(wanted, dict):
        return jsonify({"error": "No open footage request with that id"}), 404
    start, end = _parse_aware(request.form.get("start")), _parse_aware(request.form.get("end"))
    req_start, req_end = _parse_aware(wanted.get("start")), _parse_aware(wanted.get("end"))
    if (str(request.form.get("camera_id")) != str(wanted.get("camera_id")) or start is None or end is None
            or end < start or end <= req_start - timedelta(seconds=90) or start >= req_end + timedelta(seconds=90)):
        return jsonify({"error": "That segment is not part of the request"}), 400
    file = request.files.get("segment")
    data = file.read() if file else b""
    ext = clip_extension(data)
    if not ext:
        return jsonify({"error": "Send a WebM or MP4 segment"}), 400
    storage = current_app.config["STORAGE"]
    _drop_old_exports(storage, agent.organization_id)
    key = storage.save_encrypted_bytes(
        f"org_{agent.organization_id}/exports/cmd_{cmd.id}/{start.strftime('%Y%m%dT%H%M%S')}{ext}.enc", data,
        current_app.config.get("FERNET_KEY", ""))
    segments = list((cmd.result_json or {}).get("segments") or [])
    segments.append({"url": f"/api/storage/{key}", "start": start.isoformat() + "Z", "end": end.isoformat() + "Z",
                     "bytes": len(data)})
    cmd.result_json = {**(cmd.result_json or {}), "segments": sorted(segments, key=lambda x: x["start"])}
    db.session.commit()
    return jsonify({"ok": True, "url": f"/api/storage/{key}"}), 201


def _drop_old_exports(storage: Any, org_id: int) -> None:
    """Footage pulled for viewing is kept on the server for EXPORT_KEEP_HOURS only."""
    import shutil

    try:
        root = storage.get_path(f"org_{org_id}/exports")
    except ValueError:
        return
    if not root.exists():
        return
    cutoff = time.time() - EXPORT_KEEP_HOURS * 3600
    for folder in root.iterdir():
        try:
            if folder.is_dir() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue


@edge_bp.post("/cameras/<int:camera_id>/relocate")
def relocate_camera(camera_id: int):
    """Agent found this camera at a new IP (DHCP change) by MAC or ONVIF id. Only the host changes."""
    import ipaddress
    from urllib.parse import urlparse

    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401
    cam = Camera.query.filter_by(id=camera_id, organization_id=agent.organization_id).first()
    if not cam or (agent.site_id is not None and cam.site_id != agent.site_id):
        return jsonify({"error": "Camera not found"}), 404
    body = request.get_json(silent=True) or {}
    new_ip = str(body.get("new_ip") or "").strip()
    try:
        ip_obj = ipaddress.ip_address(new_ip)
    except ValueError:
        return jsonify({"error": "new_ip must be an IP address"}), 400
    if not ip_obj.is_private:
        return jsonify({"error": "Cameras can only move within the private LAN"}), 400
    same_mac = cam.mac_address and body.get("mac") and str(body["mac"]).lower() == cam.mac_address.lower()
    same_onvif = cam.onvif_id and body.get("onvif_id") and body["onvif_id"] == cam.onvif_id
    if not (same_mac or same_onvif):
        return jsonify({"error": "Device identity (MAC or ONVIF id) does not match this camera"}), 409

    fernet_key = current_app.config.get("FERNET_KEY", "")
    old_url = decrypt_secret(cam.rtsp_url_encrypted, fernet_key)
    p = urlparse(old_url)
    if not p.hostname:
        return jsonify({"error": "Camera has no network address to update"}), 409
    creds = p.netloc.rsplit("@", 1)[0] + "@" if "@" in p.netloc else ""
    port = f":{p.port}" if p.port else ""
    new_url = p._replace(netloc=f"{creds}{new_ip}{port}").geturl()
    old_ip = p.hostname
    cam.rtsp_url_encrypted = encrypt_secret(new_url, fernet_key)
    cam.rtsp_url_masked = mask_rtsp_url(new_url)
    db.session.add(AuditLog(organization_id=agent.organization_id, user_id=None, action="CAMERA_RELOCATED",
                            detail=f"Camera #{cam.id} moved {old_ip} -> {new_ip} (matched by {'MAC' if same_mac else 'ONVIF id'})"))
    db.session.commit()
    return jsonify({"ok": True, "camera_id": cam.id, "rtsp_url_masked": cam.rtsp_url_masked})
