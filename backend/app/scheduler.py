"""Background job to mark cameras offline if no heartbeat/frames for 90 seconds."""

from datetime import datetime, timedelta, timezone
import logging

from flask import Flask

from backend.app.extensions import db
from backend.app.models import Camera

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def mark_stale_cameras_offline(app: Flask) -> int:
    """Flip any online camera to offline if last_seen_at is older than CAMERA_OFFLINE_SECONDS (90s)."""
    with app.app_context():
        offline_secs = int(app.config.get("CAMERA_OFFLINE_SECONDS", 90))
        cutoff = utcnow() - timedelta(seconds=offline_secs)
        stale = Camera.query.filter(
            Camera.status == "online",
            (Camera.last_seen_at.is_(None)) | (Camera.last_seen_at < cutoff),
        ).all()
        for cam in stale:
            cam.status = "offline"
        if stale:
            db.session.commit()
        return len(stale)


def evaluate_owner_watches_job(app: Flask) -> int:
    """Legacy simulated job is retired. Live rules are evaluated at edge-event ingestion."""
    logger.info("Legacy owner-watch simulation is disabled; use OperationalRule")
    return 0
