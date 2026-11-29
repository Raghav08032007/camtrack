"""Phases 4, 5 & 6: 24x7 NVR Timeline, Unmanned Desk, Staff Uniform Filter, 2D Floorplan & Emergency Share."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from typing import Any

import cv2
import numpy as np

_FLOORPLANS: dict[int, dict[str, Any]] = {}


def build_nvr_timeline(events: list[dict[str, Any]], hours: int = 24) -> dict[str, Any]:
    """Bucket events into hourly NVR timeline slots (Moonfire / Frigate style)."""
    now = datetime.now(timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    buckets: dict[str, dict[str, Any]] = {}
    for h in range(hours):
        ts = (now - timedelta(hours=hours - 1 - h)).isoformat() + "Z"
        buckets[ts[:13]] = {"hour_utc": ts, "count": 0, "high_severity": 0, "events": []}

    for ev in events:
        occ = str(ev.get("occurred_at") or "")
        key = occ[:13]
        if key in buckets:
            buckets[key]["count"] += 1
            if ev.get("severity") == "high":
                buckets[key]["high_severity"] += 1
            buckets[key]["events"].append({"id": ev.get("id"), "type": ev.get("type"), "camera_name": ev.get("camera_name")})

    return {"hours": hours, "slots": list(buckets.values()), "total_events": len(events)}


def check_unmanned_desk(person_count: int = 0, absent_minutes: float = 12.0, threshold_minutes: float = 5.0) -> dict[str, Any]:
    """Phase 4 (Verkada-style): Alert when a cash counter / reception desk is unmanned during hours."""
    alert = person_count == 0 and absent_minutes >= threshold_minutes
    return {
        "feature": "unmanned_desk_inactivity",
        "person_count": person_count,
        "absent_minutes": absent_minutes,
        "threshold_minutes": threshold_minutes,
        "alert": alert,
        "severity": "high" if alert else "normal",
    }


def filter_staff_uniform(
    frame: np.ndarray | None,
    detections: list[dict[str, Any]],
    uniform_hue_range: tuple[int, int] = (95, 130),
) -> dict[str, Any]:
    """Phase 4 (TangoEye/Wobot-style): Exclude staff matching uniform HSV hue from customer counts."""
    staff_count = 0
    customer_count = 0
    for det in detections:
        is_staff = False
        if det.get("is_staff") is True:
            is_staff = True
        elif frame is not None and frame.size > 0 and "bbox" in det:
            h_img, w_img = frame.shape[:2]
            x1, y1, x2, y2 = det["bbox"]
            px1, py1 = max(0, int(x1 * w_img)), max(0, int(y1 * h_img))
            px2, py2 = min(w_img, int(x2 * w_img)), min(h_img, int(y2 * h_img))
            crop = frame[py1:py2, px1:px2]
            if crop.size > 0:
                hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
                mean_hue = float(np.mean(hsv[:, :, 0]))
                if uniform_hue_range[0] <= mean_hue <= uniform_hue_range[1]:
                    is_staff = True
        if is_staff:
            staff_count += 1
        else:
            customer_count += 1

    return {
        "feature": "staff_uniform_exclusion",
        "staff_count": staff_count,
        "customer_count": customer_count,
        "total_persons": staff_count + customer_count,
    }


def save_floorplan(org_id: int, name: str, pins: list[dict[str, Any]], image_url: str = "/images/hero-vision.jpg") -> dict[str, Any]:
    plan = {"org_id": org_id, "name": name, "image_url": image_url, "pins": pins}
    _FLOORPLANS[org_id] = plan
    return plan


def get_floorplan(org_id: int) -> dict[str, Any]:
    return _FLOORPLANS.get(
        org_id,
        {
            "org_id": org_id,
            "name": "Main Site Floorplan",
            "image_url": "/images/hero-vision.jpg",
            "pins": [
                {"camera_id": 1, "label": "Entrance Cam", "x": 0.22, "y": 0.35},
                {"camera_id": 2, "label": "Counter / Bay Cam", "x": 0.68, "y": 0.62},
            ],
        },
    )


def build_cross_camera_path(events: list[dict[str, Any]], limit: int = 12) -> dict[str, Any]:
    """Phase 5: Stitch sequential camera detections into a unified cross-camera movement path."""
    ordered = sorted(events, key=lambda e: str(e.get("occurred_at") or ""))[-limit:]
    hops = [
        {
            "step": idx + 1,
            "camera_id": ev.get("camera_id"),
            "camera_name": ev.get("camera_name") or f"Camera #{ev.get('camera_id')}",
            "event_type": ev.get("type"),
            "occurred_at": ev.get("occurred_at"),
        }
        for idx, ev in enumerate(ordered)
    ]
    return {"hops": hops, "cameras_traversed": len({h["camera_id"] for h in hops})}


def create_emergency_share_token(org_id: int, camera_id: int, secret: str, ttl_minutes: int = 30) -> dict[str, Any]:
    """Phase 6 (Eagle Eye-style): Signed time-limited view-only emergency link."""
    exp = int(datetime.now(timezone.utc).timestamp()) + ttl_minutes * 60
    payload = f"{org_id}:{camera_id}:{exp}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    token = f"{org_id}.{camera_id}.{exp}.{sig}"
    return {
        "token": token,
        "expires_at_epoch": exp,
        "ttl_minutes": ttl_minutes,
        "share_url": f"/api/clearcam/emergency-view/{token}",
    }


def verify_emergency_share_token(token: str, secret: str) -> tuple[bool, int | None, int | None]:
    parts = token.split(".")
    if len(parts) != 4:
        return False, None, None
    try:
        org_id, cam_id, exp = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return False, None, None
    if int(datetime.now(timezone.utc).timestamp()) > exp:
        return False, None, None
    expected_sig = hmac.new(secret.encode("utf-8"), f"{org_id}:{cam_id}:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(parts[3], expected_sig):
        return False, None, None
    return True, org_id, cam_id


_RETENTION_POLICIES: dict[int, dict[str, Any]] = {}


def set_retention_policy(org_id: int, retention_days: int = 30, max_storage_gb: float = 50.0) -> dict[str, Any]:
    """Moonfire NVR-style retention policy configuration."""
    policy = {
        "org_id": org_id,
        "retention_days": max(1, retention_days),
        "max_storage_gb": max(1.0, max_storage_gb),
        "auto_prune_enabled": True,
    }
    _RETENTION_POLICIES[org_id] = policy
    return policy


def get_retention_policy(org_id: int) -> dict[str, Any]:
    return _RETENTION_POLICIES.get(org_id, {"org_id": org_id, "retention_days": 30, "max_storage_gb": 50.0, "auto_prune_enabled": True})


def dispatch_ptz_command(camera_id: int, action: str = "preset", preset_id: int = 1, pan: float = 0.0, tilt: float = 0.0, zoom: float = 1.0) -> dict[str, Any]:
    """Agent DVR / ZoneMinder-style PTZ command dispatcher."""
    return {
        "camera_id": camera_id,
        "action": action,
        "preset_id": preset_id,
        "pan": pan,
        "tilt": tilt,
        "zoom": zoom,
        "dispatched": True,
    }
