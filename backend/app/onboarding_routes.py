"""Owner-facing camera onboarding: queue discover/probe jobs for the site's edge agent,
add cameras from a successful probe, send a test alert, and expose the brand library."""

from __future__ import annotations

import ipaddress
import json
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import alerts as alert_engine
from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, EdgeAgent, EdgeCommand, Event, Organization, Site
from edge_core.camera_probe import FIXES
from edge_core.crypto import decrypt_secret, encrypt_secret, mask_rtsp_url
from edge_core.rtsp_library import parse_stream_link, public_library
from edge_core.usb_camera import GRIDS

onboarding_bp = Blueprint("onboarding", __name__, url_prefix="/api")

COMMAND_KINDS = ("discover", "probe", "export_recording")
EXPORT_MAX_SECONDS = 600  # one footage request covers at most 10 minutes


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _can_manage() -> bool:
    return str(get_jwt().get("role") or "owner") in ("owner", "manager")


def _agent_or_404(agent_id: int) -> EdgeAgent | None:
    return EdgeAgent.query.filter_by(id=agent_id, organization_id=_org_id()).first()


def _validate_probe_payload(p: dict[str, Any]) -> str | None:
    if "usb_index" in p:
        try:
            if not 0 <= int(p["usb_index"]) <= 9:
                return "usb_index must be 0-9"
        except (TypeError, ValueError):
            return "usb_index must be a number"
        try:
            grid, cell = int(p.get("grid") or 1), int(p.get("cell") or 1)
        except (TypeError, ValueError):
            return "grid and cell must be numbers"
        if grid not in (1, *GRIDS) or not 1 <= cell <= grid * grid:
            return "grid must be 1, 2, 3 or 4, and cell one of its cameras"
        return None
    if p.get("stream_url"):
        link = parse_stream_link(p["stream_url"])
        if link is None:
            return "Paste the full link, like rtsp://192.168.1.20:554/stream1, with the camera's IP address in it"
        p["ip"] = link["ip"]  # the address that is checked below is the one that will be opened
    try:
        ip = ipaddress.ip_address(str(p.get("ip") or "").strip())
    except ValueError:
        return "ip must be the camera's IP address on the shop network"
    if not (ip.is_private or ip.is_loopback):
        return "Cameras are reached on the shop's private network; public IPs are not probed"
    for key in ("rtsp_port", "channel"):
        if p.get(key) not in (None, ""):
            try:
                int(p[key])
            except (TypeError, ValueError):
                return f"{key} must be a number"
    if p.get("stream") not in (None, "main", "sub"):
        return "stream must be main or sub"
    return None


@onboarding_bp.get("/rtsp-library")
@jwt_required()
def rtsp_library():
    return jsonify({"brands": public_library(), "fixes": FIXES,
                    "windows_installer_url": current_app.config.get("WINDOWS_INSTALLER_URL") or None})


def _validate_export(agent: EdgeAgent, p: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """A footage request: one of this box's cameras with recording on, and a time range of at most 10 min."""
    from backend.app.event_search import parse_aware

    try:
        cam_id = int(p.get("camera_id"))
    except (TypeError, ValueError):
        return None, "camera_id must be a number"
    from backend.app.edge_routes import camera_agent

    cam = Camera.query.filter_by(id=cam_id, organization_id=agent.organization_id).first()
    owner = camera_agent(cam) if cam else None
    if not cam or owner is None or owner.id != agent.id:
        return None, "That camera is not connected through this CamTrack box"
    start, err = parse_aware(p.get("start"), "start")
    if err or start is None:
        return None, err or "start is required"
    end, err = parse_aware(p.get("end"), "end")
    if err or end is None:
        return None, err or "end is required"
    if not 0 < (end - start).total_seconds() <= EXPORT_MAX_SECONDS:
        return None, "Ask for between 1 second and 10 minutes of footage"
    org = db.session.get(Organization, agent.organization_id)
    # Phase 12: with the shop's face-blur setting on (the default), the box blurs faces before footage leaves it
    return {"camera_id": cam.id, "start": start.isoformat() + "Z", "end": end.isoformat() + "Z",
            "blur": bool(org.privacy_blur_default if org else True)}, None


@onboarding_bp.post("/edge-agents/<int:agent_id>/commands")
@jwt_required()
def create_command(agent_id: int):
    body = request.get_json(silent=True) or {}
    kind = body.get("kind")
    payload = body.get("payload") or {}
    if kind != "export_recording" and not _can_manage():  # anyone in the shop may watch its recordings
        return jsonify({"error": "Only owners or managers can set up cameras."}), 403
    agent = _agent_or_404(agent_id)
    if not agent:
        return jsonify({"error": "Edge agent not found"}), 404
    if kind not in COMMAND_KINDS or not isinstance(payload, dict):
        return jsonify({"error": f"kind must be one of {', '.join(COMMAND_KINDS)}"}), 400
    export_request = None
    if kind == "export_recording":
        export_request, err = _validate_export(agent, payload)
        if err:
            return jsonify({"error": err, "reason_code": "INVALID_INPUT"}), 400
        payload = export_request
    if kind == "probe":
        err = _validate_probe_payload(payload)
        if err:
            return jsonify({"error": err, "reason_code": "INVALID_INPUT"}), 400
    if kind == "discover" and payload.get("network"):
        try:
            net = ipaddress.ip_network(str(payload["network"]), strict=False)
        except ValueError:
            return jsonify({"error": "network must look like 192.168.1.0/24"}), 400
        if not net.is_private or net.num_addresses > 1024:
            return jsonify({"error": "Only private networks of /22 or smaller can be scanned"}), 400
    if not agent.is_online(int(current_app.config.get("CAMERA_OFFLINE_SECONDS", 90))):
        return jsonify({"error": FIXES["AGENT_OFFLINE"], "reason_code": "AGENT_OFFLINE"}), 409

    cmd = EdgeCommand(
        organization_id=agent.organization_id,
        edge_agent_id=agent.id,
        created_by_user_id=int(get_jwt_identity()),
        kind=kind,
        status="pending",
        payload_encrypted=encrypt_secret(json.dumps(payload), current_app.config.get("FERNET_KEY", "")),
        result_json={"request": export_request} if export_request else None,
    )
    db.session.add(cmd)
    if export_request:  # who looked at which footage, and when
        db.session.add(AuditLog(organization_id=agent.organization_id, user_id=int(get_jwt_identity()),
                                action="EXPORT_RECORDING",
                                detail=f"Camera #{export_request['camera_id']} {export_request['start']} to {export_request['end']}"))
    db.session.commit()
    return jsonify(cmd.to_dict()), 202


@onboarding_bp.get("/edge-agents/<int:agent_id>/commands/<int:command_id>")
@jwt_required()
def get_command(agent_id: int, command_id: int):
    cmd = EdgeCommand.query.filter_by(id=command_id, edge_agent_id=agent_id, organization_id=_org_id()).first()
    if not cmd:
        return jsonify({"error": "Command not found"}), 404
    if cmd.status == "pending":
        from backend.app.edge_routes import _expire_stale_commands

        _expire_stale_commands(agent_id)
        db.session.commit()
    return jsonify(cmd.to_dict())


@onboarding_bp.post("/sites/<int:site_id>/cameras/from-probe")
@jwt_required()
def add_camera_from_probe(site_id: int):
    """Create a camera from a successful probe. The stream URL never passes through the browser."""
    if not _can_manage():
        return jsonify({"error": "Only owners or managers can add cameras."}), 403
    org_id = _org_id()
    site = Site.query.filter_by(id=site_id, organization_id=org_id).first()
    if not site:
        return jsonify({"error": "Site not found"}), 404
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()[:120]
    if not name:
        return jsonify({"error": "Give the camera a name, e.g. Counter or Door"}), 400
    cmd = EdgeCommand.query.filter_by(id=int(body.get("command_id") or 0), organization_id=org_id, kind="probe").first()
    if not cmd or cmd.status != "done" or not cmd.result_secret_encrypted:
        return jsonify({"error": "That camera check has not succeeded yet", "reason_code": "PROBE_NOT_READY"}), 409
    agent = db.session.get(EdgeAgent, cmd.edge_agent_id)
    if not agent or (agent.site_id is not None and agent.site_id != site.id):
        return jsonify({"error": "This camera was found by a box at a different site"}), 409

    from backend.app.billing import limit_reached

    over = limit_reached(org_id)  # Phase 12: only when billing is enforced
    if over:
        return jsonify(over), 403

    fernet_key = current_app.config.get("FERNET_KEY", "")
    url = decrypt_secret(cmd.result_secret_encrypted, fernet_key)
    res = cmd.result_json or {}
    ver = res.get("verification") or {}
    cam = Camera(
        organization_id=org_id,
        site_id=site.id,
        edge_agent_id=agent.id,
        name=name,
        rtsp_url_encrypted=encrypt_secret(url, fernet_key),
        rtsp_url_masked=mask_rtsp_url(url),
        status="offline",
        source_kind="usb" if url.startswith("usb://") else ("http" if url.startswith("http") else "rtsp"),
        brand=(res.get("brand") or None) and str(res.get("brand"))[:40],
        mac_address=(res.get("mac") or None) and str(res["mac"]).lower()[:17],
        onvif_id=(res.get("onvif_id") or None) and str(res["onvif_id"])[:128],
        stream_path=(res.get("path") or None) and str(res["path"])[:255],
        resolution=ver.get("resolution"),
        fps=ver.get("fps"),
    )
    db.session.add(cam)
    cmd.result_secret_encrypted = None  # single use
    db.session.add(AuditLog(organization_id=org_id, user_id=int(get_jwt_identity()), action="CREATE_CAMERA",
                            detail=f"Added camera '{name}' to site #{site.id} via edge probe #{cmd.id}"))
    db.session.commit()
    return jsonify(cam.to_dict()), 201


@onboarding_bp.post("/cameras/<int:camera_id>/test-alert")
@jwt_required()
def send_test_alert(camera_id: int):
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    now = _utcnow()
    event = Event(organization_id=org_id, camera_id=cam.id, type="test_alert", severity="low", occurred_at=now,
                  meta_json={"note": "Test alert sent during setup"})
    db.session.add(event)
    db.session.flush()
    rows = alert_engine.queue_notice(org_id, f"Test alert: {cam.name} is connected. You will get alerts here.",
                                     kind="test", respect_quiet_hours=False)
    db.session.commit()
    results = alert_engine.send_now(rows)  # the owner is waiting on this screen, so send it now
    sent = [r for r in results if r.status == "sent"]
    names = {"telegram": "Telegram", "email": "email", "web_push": "this browser"}
    if sent:
        message = "Test alert sent to " + ", ".join(sorted({names.get(r.channel_type, r.channel_type) for r in sent})) + "."
    elif not results:
        message = "Saved in Events. Connect Telegram, email or browser alerts in Settings to get alerts on your phone."
    else:
        message = "The alert channel did not accept the message: " + (results[0].error or "unknown error") + \
            ". Check the channel in Settings."
    return jsonify({
        "event_id": event.id,
        "channels": len(results),
        "telegram_sent": sum(1 for r in sent if r.channel_type == "telegram"),
        "deliveries": [r.to_dict() for r in results],
        "message": message,
    })
