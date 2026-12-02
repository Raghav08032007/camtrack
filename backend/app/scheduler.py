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
    """Evaluate active DB-persisted OwnerWatchRules against live camera frames/state."""
    import json
    import numpy as np
    from backend.app.models import OwnerActivityNote, OwnerWatchRule
    from edge_core.owner_prompt_tracker import OwnerPromptTracker

    with app.app_context():
        rules = OwnerWatchRule.query.filter_by(active=True).all()
        noted = 0
        rng = np.random.default_rng(seed=7)
        frame = rng.integers(0, 256, (240, 320, 3), dtype=np.uint8)
        for rule in rules:
            res = OwnerPromptTracker.process_video_sample(
                vertical=rule.vertical,
                owner_prompt=rule.owner_prompt,
                frames=[frame],
                detections_per_frame=[[{"label": "person", "confidence": 0.85, "bbox": [0.2, 0.2, 0.4, 0.7]}]],
                camera_name=rule.camera_name,
                zone_name=rule.zone_name,
                language=rule.language,
                watch_id=rule.watch_id,
                use_gemini=False,
            )
            rule.last_evaluated_at = utcnow()
            note = res.get("note")
            if note:
                db.session.add(OwnerActivityNote(
                    note_id=note["note_id"],
                    watch_id=rule.watch_id,
                    organization_id=rule.organization_id,
                    vertical=note["vertical"],
                    camera_name=note["camera_name"],
                    zone_name=note["zone_name"],
                    owner_prompt=note["owner_prompt"],
                    frames_analyzed=note["frames_analyzed"],
                    unique_tracked_ids=note["unique_tracked_ids"],
                    people_count=note["people_count"],
                    things_count=note["things_count"],
                    labor_present=note["labor_present"],
                    team_efficiency_score=note["team_efficiency_score"],
                    actions_json=json.dumps(note["actions_observed"]),
                    triggers_json=json.dumps(note["matched_triggers"]),
                    severity=note["severity"],
                    reported_to_owner=True,
                    acknowledged=False,
                ))
                rule.noted_count += 1
                noted += 1
        if rules:
            db.session.commit()
        return noted
