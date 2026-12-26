"""Background job to mark cameras offline if no heartbeat/frames for 90 seconds."""

from datetime import datetime, timedelta, timezone

from flask import Flask

from backend.app.extensions import db
from backend.app.camera_status import set_camera_status
from backend.app.models import Camera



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
            # it stopped being seen at last_seen_at, not when this check noticed
            set_camera_status(cam, "offline", at=cam.last_seen_at or utcnow(), source="stale_check")
        if stale:
            db.session.commit()
        return len(stale)




def alert_offline_sites(app: Flask) -> int:
    """Alert once when a site's edge agent stops sending heartbeats ("offline since HH:MM", shop's local time)."""
    from backend.app import alerts as alert_engine
    from backend.app.models import EdgeAgent, Organization, Site

    with app.app_context():
        offline_secs = int(app.config.get("CAMERA_OFFLINE_SECONDS", 90))
        cutoff = utcnow() - timedelta(seconds=offline_secs)
        agents = EdgeAgent.query.filter(
            EdgeAgent.last_heartbeat_at.isnot(None),
            EdgeAgent.last_heartbeat_at < cutoff,
            EdgeAgent.offline_alerted_at.is_(None),
        ).all()
        for agent in agents:
            site = db.session.get(Site, agent.site_id) if agent.site_id else None
            zone = alert_engine.org_zone(db.session.get(Organization, agent.organization_id))
            since = alert_engine.to_local(agent.last_heartbeat_at, zone).strftime("%H:%M")
            alert_engine.queue_notice(
                agent.organization_id,
                f"{site.name if site else agent.name} offline since {since}. "
                "Check the CamTrack box has power and internet.",
                respect_quiet_hours=False,
            )
            agent.offline_alerted_at = utcnow()
            from backend.app.edge_routes import camera_agent, _agent_cameras

            for cam in _agent_cameras(agent):  # the cameras this agent runs, including ones added by URL
                runner = camera_agent(cam)
                if runner is not None and runner.id == agent.id:
                    set_camera_status(cam, "offline", at=agent.last_heartbeat_at, source="agent_silent")
        if agents:
            db.session.commit()
            alert_engine.wake_worker()
        return len(agents)


def send_scheduled_reports(app: Flask) -> int:
    """Send yesterday's report at each shop's report hour, and last week's on Monday (shop's local time)."""
    from backend.app import alerts as alert_engine
    from backend.app.reports import report_text, period_report
    from backend.app.models import Organization

    sent = 0
    with app.app_context():
        for org in Organization.query.filter(Organization.report_hour.isnot(None)).all():
            zone = alert_engine.org_zone(org)
            local_now = alert_engine.to_local(utcnow(), zone)
            if local_now.hour < int(org.report_hour):
                continue
            yesterday = local_now.date() - timedelta(days=1)
            if org.last_daily_report_on != yesterday:
                rep = period_report(org.id, "day", yesterday)
                alert_engine.queue_notice(org.id, report_text(rep), kind="report", respect_quiet_hours=False)
                org.last_daily_report_on = yesterday
                sent += 1
            week_start = local_now.date() - timedelta(days=local_now.weekday() + 7)
            if local_now.weekday() == 0 and org.last_weekly_report_on != week_start:
                rep = period_report(org.id, "week", week_start)
                alert_engine.queue_notice(org.id, report_text(rep), kind="report", respect_quiet_hours=False)
                org.last_weekly_report_on = week_start
                sent += 1
        if sent:
            db.session.commit()
            alert_engine.wake_worker()
    return sent
