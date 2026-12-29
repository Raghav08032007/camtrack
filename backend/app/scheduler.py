"""Background job to mark cameras offline if no heartbeat/frames for 90 seconds."""

from datetime import datetime, timedelta, timezone

from flask import Flask

from backend.app.extensions import db
from backend.app.camera_status import set_camera_status
from backend.app.models import Camera, CameraStatusChange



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


RECOVERED_AFTER_S = 30  # a camera that only flickers back for a moment is not "working again"


def alert_offline_cameras(app: Flask) -> int:
    """Alert once when a camera stops while its shop PC is still online, and once when it works again.
    A silent shop PC is alert_offline_sites' job: its cameras are not counted as down here, so one power cut is one
    message, and cameras get CAMERA_DOWN_ALERT_SECONDS to connect after the PC is back."""
    from backend.app import alerts as alert_engine
    from backend.app.edge_routes import camera_agent
    from backend.app.models import Organization, Site

    def last_change(cam: Camera, *where) -> datetime:
        row = CameraStatusChange.query.filter(CameraStatusChange.camera_id == cam.id, *where).order_by(
            CameraStatusChange.id.desc()).first()
        return row.changed_at if row else (cam.last_seen_at or cam.created_at)

    with app.app_context():
        now = utcnow()
        wait = timedelta(seconds=int(app.config.get("CAMERA_DOWN_ALERT_SECONDS", 60)))
        agent_secs = int(app.config.get("CAMERA_OFFLINE_SECONDS", 90))
        down: dict[tuple[int, int], list[Camera]] = {}
        back: dict[tuple[int, int], list[Camera]] = {}
        cams = Camera.query.filter(
            Camera.last_seen_at.isnot(None),  # one that never worked is still being set up
            (Camera.status == "offline") | Camera.down_seen_at.isnot(None) | Camera.down_alerted_at.isnot(None),
        ).order_by(Camera.id).all()
        for cam in cams:
            key = (cam.organization_id, cam.site_id)
            agent = camera_agent(cam)
            if cam.status != "offline" or agent is None or not agent.is_online(agent_secs):
                cam.down_seen_at = None
                if cam.down_alerted_at and cam.status == "online" and now - last_change(cam) >= timedelta(seconds=RECOVERED_AFTER_S):
                    cam.down_alerted_at = None
                    back.setdefault(key, []).append(cam)
            elif cam.down_seen_at is None:
                cam.down_seen_at = now
            elif cam.down_alerted_at is None and now - cam.down_seen_at >= wait:
                cam.down_alerted_at = now
                down.setdefault(key, []).append(cam)
        for (org_id, site_id), group in down.items():  # one message per shop: a dead DVR takes all its cameras with it
            zone = alert_engine.org_zone(db.session.get(Organization, org_id))
            since = min(last_change(c, CameraStatusChange.status == "offline") for c in group)
            names = ", ".join(c.name for c in group)
            alert_engine.queue_notice(
                org_id,
                f"{db.session.get(Site, site_id).name}: {names} not working since "
                f"{alert_engine.to_local(since, zone).strftime('%H:%M')}. "
                + ("Check its power and cable." if len(group) == 1 else "Check their power and cables, and the DVR if they share one."),
                respect_quiet_hours=False,
            )
        for (org_id, site_id), group in back.items():
            alert_engine.queue_notice(org_id, f"{db.session.get(Site, site_id).name}: {', '.join(c.name for c in group)} working again.",
                                      respect_quiet_hours=False)
        db.session.commit()
        if down or back:
            alert_engine.wake_worker()
        return sum(map(len, down.values()))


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
