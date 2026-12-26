"""Phase 2: every camera status change goes through here and is kept, so uptime can be measured later."""

from datetime import datetime
from typing import Optional

from backend.app.extensions import db
from backend.app.models import Camera, CameraStatusChange, utcnow


def set_camera_status(cam: Camera, status: str, *, at: Optional[datetime] = None, source: str = "") -> bool:
    """Set cam.status and record the change. Returns False (and records nothing) when the status is unchanged."""
    status = str(status or "offline")[:16]
    if cam.status == status:
        return False
    db.session.add(CameraStatusChange(
        organization_id=cam.organization_id, camera_id=cam.id, status=status, previous=cam.status,
        changed_at=at or utcnow(), source=source[:24] or None,
    ))
    cam.status = status
    return True
