"""Multi-tenant SQLAlchemy models scoped by organization_id."""

from datetime import datetime, timezone
from typing import Any

from backend.app.extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Organization(db.Model):
    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    business_type = db.Column(db.String(48), nullable=False, default="retail")
    quiet_hours_start = db.Column(db.Integer, nullable=True)  # 0..23
    quiet_hours_end = db.Column(db.Integer, nullable=True)    # 0..23
    privacy_blur_default = db.Column(db.Boolean, nullable=False, default=True)
    cloud_ai_opt_in = db.Column(db.Boolean, nullable=False, default=False)
    subscription_tier = db.Column(db.String(32), nullable=False, default="professional")
    retention_days = db.Column(db.Integer, nullable=False, default=30)
    max_storage_gb = db.Column(db.Float, nullable=False, default=50.0)
    floorplan_json = db.Column(db.JSON, nullable=True)
    # Phase 4: the shop's clock. Quiet hours, rule schedules and daily/weekly reports use this time zone.
    timezone = db.Column(db.String(64), nullable=False, default="Asia/Kolkata", server_default="Asia/Kolkata")
    quiet_hours_allow_high = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    report_hour = db.Column(db.Integer, nullable=True)  # local hour to send yesterday's report (and Monday's weekly)
    last_daily_report_on = db.Column(db.Date, nullable=True)
    last_weekly_report_on = db.Column(db.Date, nullable=True)
    # Phase 7: {} = not set; {"days": [0-6], "start": "09:00", "end": "21:00"} in the shop's time zone
    opening_hours = db.Column(db.JSON, nullable=True)
    # Phase 8: the owner's answers to the setup questions: {"goals": [...], "camera_views": {camera name: view}}
    business_profile = db.Column(db.JSON, nullable=True)
    # Phase 10: number plates are personal data. Off by default; while off, plate text from the edge is dropped.
    plate_reading_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Search in alert photos (picture_search.py). Off by default: it describes the people in the shop's photos.
    picture_search_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "opening_hours": dict(self.opening_hours or {}),
            "business_profile": dict(self.business_profile or {}),
            "business_type": self.business_type,
            "timezone": self.timezone or "Asia/Kolkata",
            "quiet_hours_allow_high": bool(self.quiet_hours_allow_high),
            "report_hour": self.report_hour,
            "quiet_hours_start": self.quiet_hours_start,
            "quiet_hours_end": self.quiet_hours_end,
            "privacy_blur_default": self.privacy_blur_default,
            "cloud_ai_opt_in": self.cloud_ai_opt_in,
            "subscription_tier": self.subscription_tier,
            "created_at": self.created_at.isoformat() + "Z",
        }


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email = db.Column(db.String(180), nullable=False, unique=True, index=True)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(24), nullable=False, default="owner")  # owner | manager | installer
    # Phase 12: the TOTP secret is stored Fernet-encrypted (see mfa_routes.secret_of); older plain values are
    # encrypted on next use. mfa_last_step is the last code's 30-second step, so a code cannot be used twice.
    mfa_secret = db.Column(db.String(255), nullable=True)
    mfa_enabled = db.Column(db.Boolean, nullable=False, default=False)
    mfa_last_step = db.Column(db.BigInteger, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # Phase 11: branches this login may see. None = every branch (the owner always sees every branch).
    site_ids = db.Column(db.JSON, nullable=True)
    # Raised by a new password: every login token carries the number it was made with, so older ones stop working
    session_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # When the owner proved the address is theirs (account_email.py). Empty on a server that sends no email.
    email_confirmed_at = db.Column(db.DateTime, nullable=True)

    def branch_ids(self) -> list[int] | None:
        """The branches this login is limited to, or None for all of them."""
        if self.role == "owner" or self.site_ids is None:
            return None
        return sorted({int(x) for x in self.site_ids})

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "email": self.email,
            "name": self.name,
            "role": self.role,
            "site_ids": self.branch_ids(),
            "mfa_enabled": bool(self.mfa_enabled),
            "created_at": self.created_at.isoformat() + "Z",
        }


class AccountCode(db.Model):
    """A code to confirm an email address, or a link to choose a new password (account_email.py). Kept for a day."""

    __tablename__ = "account_codes"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = db.Column(db.String(12), nullable=False)  # confirm | reset
    email = db.Column(db.String(180), nullable=False)  # where it was sent; empty when made on the server
    code_hash = db.Column(db.String(64), nullable=False, index=True)
    tries = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Site(db.Model):
    __tablename__ = "sites"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False)
    address = db.Column(db.String(255), nullable=True)
    timezone = db.Column(db.String(64), nullable=False, default="Asia/Kolkata")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    cameras = db.relationship("Camera", back_populates="site", cascade="all, delete-orphan", lazy="dynamic")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "address": self.address or "",
            "timezone": self.timezone,
            "created_at": self.created_at.isoformat() + "Z",
        }


class EdgeAgent(db.Model):
    __tablename__ = "edge_agents"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    api_key_hash = db.Column(db.String(128), nullable=False, unique=True, index=True)
    last_heartbeat_at = db.Column(db.DateTime, nullable=True)
    offline_alerted_at = db.Column(db.DateTime, nullable=True)
    agent_version = db.Column(db.String(32), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # Phase 3: the agent's delivery report from its last heartbeat (ledger, last_seq, pending and
    # rejected sequence ranges, clips dropped) and its clock offset (server time minus agent time).
    delivery_json = db.Column(db.JSON, nullable=True)
    clock_skew_s = db.Column(db.Float, nullable=True)

    def is_online(self, offline_seconds: int = 90) -> bool:
        if not self.last_heartbeat_at:
            return False
        return (utcnow().replace(tzinfo=None) - self.last_heartbeat_at).total_seconds() <= offline_seconds

    def to_dict(self) -> dict[str, Any]:
        online = self.is_online()
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "name": self.name,
            "online": online,
            "offline_since": (self.last_heartbeat_at.isoformat() + "Z") if (self.last_heartbeat_at and not online) else None,
            "agent_version": self.agent_version,
            "last_heartbeat_at": self.last_heartbeat_at.isoformat() + "Z" if self.last_heartbeat_at else None,
            "created_at": self.created_at.isoformat() + "Z",
        }


class EdgeCommand(db.Model):
    """Job for an edge agent (discover / probe / snapshot). Agents poll for these over HTTPS,
    so the shop network needs no open ports. Secrets in the payload are Fernet-encrypted and
    wiped once the job finishes."""

    __tablename__ = "edge_commands"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    edge_agent_id = db.Column(
        db.Integer, db.ForeignKey("edge_agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind = db.Column(db.String(24), nullable=False)  # discover | probe | snapshot
    status = db.Column(db.String(16), nullable=False, default="pending")  # pending|running|done|failed|expired
    payload_encrypted = db.Column(db.Text, nullable=True)
    result_json = db.Column(db.JSON, nullable=True)
    result_secret_encrypted = db.Column(db.Text, nullable=True)  # working stream URL with credentials
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    picked_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "edge_agent_id": self.edge_agent_id,
            "kind": self.kind,
            "status": self.status,
            "result": self.result_json,
            "has_stream": bool(self.result_secret_encrypted),
            "created_at": self.created_at.isoformat() + "Z",
            "completed_at": self.completed_at.isoformat() + "Z" if self.completed_at else None,
        }


class PairingCode(db.Model):
    """Single-use, hashed 6-character pairing code for one-code edge agent onboarding."""
    __tablename__ = "pairing_codes"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(
        db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    code_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    edge_agent_id = db.Column(
        db.Integer, db.ForeignKey("edge_agents.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Camera(db.Model):
    __tablename__ = "cameras"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    edge_agent_id = db.Column(db.Integer, db.ForeignKey("edge_agents.id", ondelete="SET NULL"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    rtsp_url_encrypted = db.Column(db.Text, nullable=False)
    rtsp_url_masked = db.Column(db.String(512), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="offline")  # online | offline | degraded
    last_seen_at = db.Column(db.DateTime, nullable=True)
    resolution = db.Column(db.String(32), nullable=True)
    fps = db.Column(db.Float, nullable=True)
    source_kind = db.Column(db.String(16), nullable=False, default="rtsp")  # rtsp | http | usb
    brand = db.Column(db.String(40), nullable=True)
    mac_address = db.Column(db.String(17), nullable=True)
    onvif_id = db.Column(db.String(128), nullable=True)
    stream_path = db.Column(db.String(255), nullable=True)
    health_state = db.Column(db.String(16), nullable=True)  # ok|blocked|dark|blurred|moved|frozen|offline
    health_detail = db.Column(db.String(255), nullable=True)
    health_checked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # Phase 3: continuous recording on the edge PC; off until the owner turns it on (footage stays on site)
    recording_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # scheduler.alert_offline_cameras: when it first saw the camera down while its shop PC was online, and when it told
    # the owner (until the camera works again)
    down_seen_at = db.Column(db.DateTime, nullable=True)
    down_alerted_at = db.Column(db.DateTime, nullable=True)

    site = db.relationship("Site", back_populates="cameras")
    zones = db.relationship("Zone", back_populates="camera", cascade="all, delete-orphan", lazy="dynamic")
    events = db.relationship("Event", back_populates="camera", cascade="all, delete-orphan", lazy="dynamic")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "edge_agent_id": self.edge_agent_id,
            "name": self.name,
            "rtsp_url": self.rtsp_url_masked,
            "status": self.status,
            "last_seen_at": self.last_seen_at.isoformat() + "Z" if self.last_seen_at else None,
            "resolution": self.resolution,
            "fps": self.fps,
            "source_kind": self.source_kind,
            "brand": self.brand,
            "mac_address": self.mac_address,
            "stream_path": self.stream_path,
            "health_state": self.health_state,
            "health_detail": self.health_detail,
            "health_checked_at": self.health_checked_at.isoformat() + "Z" if self.health_checked_at else None,
            "created_at": self.created_at.isoformat() + "Z",
            "recording_enabled": bool(self.recording_enabled),
        }


class Zone(db.Model):
    __tablename__ = "zones"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(24), nullable=False, default="intrusion")  # intrusion | line | count
    polygon_json = db.Column(db.JSON, nullable=False, default=list)
    schedule_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    camera = db.relationship("Camera", back_populates="zones")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "camera_id": self.camera_id,
            "name": self.name,
            "type": self.type,
            "polygon_json": self.polygon_json or [],
            "schedule_json": self.schedule_json or {},
            "created_at": self.created_at.isoformat() + "Z",
        }


class CameraStatusChange(db.Model):
    """Phase 2: one row each time a camera's status changes, so a live run knows the hours it was really online."""

    __tablename__ = "camera_status_changes"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(16), nullable=False)
    previous = db.Column(db.String(16), nullable=True)  # null on the starting row written by the migration
    changed_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    source = db.Column(db.String(24), nullable=True)  # heartbeat | event | stale_check | agent_silent | test | migration


class Event(db.Model):
    __tablename__ = "events"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    source_uid = db.Column(db.String(36), nullable=True, unique=True, index=True)
    type = db.Column(db.String(48), nullable=False)
    severity = db.Column(db.String(16), nullable=False, default="medium")  # low | medium | high
    occurred_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    snapshot_path = db.Column(db.String(255), nullable=True)
    clip_path = db.Column(db.String(255), nullable=True)
    meta_json = db.Column(db.JSON, nullable=False, default=dict)
    feedback = db.Column(db.String(16), nullable=True)  # null | up | down
    # Phase 3: the edge agent's ledger and sequence number, to prove no event was lost on the way.
    agent_ledger = db.Column(db.String(32), nullable=True)
    agent_seq = db.Column(db.Integer, nullable=True)

    __table_args__ = (
        db.Index("ix_events_ledger_seq", "agent_ledger", "agent_seq"),
        db.Index("ix_events_org_time", "organization_id", "occurred_at"),
    )

    camera = db.relationship("Camera", back_populates="events")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "camera_id": self.camera_id,
            "camera_name": self.camera.name if self.camera else None,
            "type": self.type,
            "severity": self.severity,
            "occurred_at": self.occurred_at.isoformat() + "Z",
            "snapshot_url": f"/api/storage/{self.snapshot_path}" if self.snapshot_path else None,
            "clip_url": f"/api/storage/{self.clip_path}" if self.clip_path else None,
            "meta_json": self.meta_json or {},
            "feedback": self.feedback,
        }


class AlertChannel(db.Model):
    __tablename__ = "alert_channels"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type = db.Column(db.String(32), nullable=False, default="telegram")
    config_json = db.Column(db.JSON, nullable=False, default=dict)
    min_severity = db.Column(db.String(16), nullable=False, default="medium")
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        safe_cfg = dict(self.config_json or {})
        if "bot_token_encrypted" in safe_cfg:
            safe_cfg["bot_token_configured"] = bool(safe_cfg.pop("bot_token_encrypted"))
        if self.type == "web_push":  # browser keys stay on the server; show only how many browsers
            subs = list(safe_cfg.pop("subscriptions", None) or [])
            if safe_cfg.pop("endpoint", None):
                subs.append({})
            safe_cfg.pop("keys", None)
            safe_cfg["browsers"] = len(subs)
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "type": self.type,
            "config_json": safe_cfg,
            "min_severity": self.min_severity,
            "enabled": self.enabled,
            "created_at": self.created_at.isoformat() + "Z",
        }


class AlertRule(db.Model):
    """Phase 4: when an event becomes an alert, and where it goes.

    A rule matches events by type, camera, zone, severity and a weekly schedule (in the shop's time zone), can
    require several matching events in a window or a measured value over a threshold, and is held back by a
    cool-down. Every alert records the rule that fired it (AlertDelivery.rule_id).
    """

    __tablename__ = "alert_rules"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    event_types = db.Column(db.JSON, nullable=False, default=list)  # ["*"] = every type
    camera_ids = db.Column(db.JSON, nullable=False, default=list)  # [] = every camera
    zone_ids = db.Column(db.JSON, nullable=False, default=list)  # [] = every zone (and events without one)
    min_severity = db.Column(db.String(16), nullable=False, default="medium")
    schedule_json = db.Column(db.JSON, nullable=False, default=dict)  # {} = always; {"days": [0-6], "start", "end"}
    min_count = db.Column(db.Integer, nullable=False, default=1)
    window_minutes = db.Column(db.Integer, nullable=False, default=10)
    field = db.Column(db.String(48), nullable=True)  # a measured value from the metric catalogue
    field_min = db.Column(db.Float, nullable=True)
    cooldown_seconds = db.Column(db.Integer, nullable=False, default=300)
    channel_ids = db.Column(db.JSON, nullable=False, default=list)  # [] = every enabled channel
    send_in_quiet_hours = db.Column(db.Boolean, nullable=False, default=False)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "enabled": self.enabled,
            "event_types": list(self.event_types or []), "camera_ids": list(self.camera_ids or []),
            "zone_ids": list(self.zone_ids or []), "min_severity": self.min_severity,
            "schedule": dict(self.schedule_json or {}), "min_count": self.min_count,
            "window_minutes": self.window_minutes, "field": self.field, "field_min": self.field_min,
            "cooldown_seconds": self.cooldown_seconds, "channel_ids": list(self.channel_ids or []),
            "send_in_quiet_hours": self.send_in_quiet_hours, "is_default": self.is_default,
            "created_at": self.created_at.isoformat() + "Z",
            "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None,
        }


class RuleChange(db.Model):
    """Phase 7: every change to an alert rule, with the rule before and after, so any change can be undone.

    action: create | update | delete. source: assistant | rules_page | undo. undone_by points at the change that
    reversed this one.
    """

    __tablename__ = "rule_changes"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    rule_id = db.Column(db.Integer, nullable=True)  # no foreign key: a deleted rule keeps its history
    rule_name = db.Column(db.String(120), nullable=False)
    action = db.Column(db.String(16), nullable=False)
    source = db.Column(db.String(16), nullable=False, default="rules_page")
    before_json = db.Column(db.JSON, nullable=True)
    after_json = db.Column(db.JSON, nullable=True)
    request_text = db.Column(db.String(500), nullable=True)  # the owner's words, for assistant changes
    undone_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "rule_id": self.rule_id, "rule_name": self.rule_name, "action": self.action,
                "source": self.source, "before": self.before_json, "after": self.after_json,
                "request_text": self.request_text, "undone_by": self.undone_by, "user_id": self.user_id,
                "created_at": self.created_at.isoformat() + "Z"}


class AlertDelivery(db.Model):
    """Phase 4: one alert (or notice, or report) on one channel: queued, sent, failed or held back, and why.

    For an alert, latency_s is the time from the event happening to the channel accepting the message
    (Telegram's API answering ok, the mail server accepting it, the push service answering 201). That is not the
    moment a phone shows it, which no channel reports back.
    """

    __tablename__ = "alert_deliveries"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind = db.Column(db.String(16), nullable=False, default="alert")  # alert | notice | report | test
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=True, index=True)
    rule_id = db.Column(db.Integer, db.ForeignKey("alert_rules.id", ondelete="SET NULL"), nullable=True, index=True)
    rule_name = db.Column(db.String(120), nullable=True)  # kept if the rule is later deleted
    channel_id = db.Column(db.Integer, db.ForeignKey("alert_channels.id", ondelete="SET NULL"), nullable=True)
    channel_type = db.Column(db.String(24), nullable=True)
    status = db.Column(db.String(16), nullable=False, default="pending")  # pending | sent | failed | suppressed
    reason = db.Column(db.String(48), nullable=True)
    text = db.Column(db.Text, nullable=True)  # notices and reports carry their own text
    attempts = db.Column(db.Integer, nullable=False, default=0)
    next_attempt_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    latency_s = db.Column(db.Float, nullable=True)
    send_ms = db.Column(db.Float, nullable=True)
    provider_ref = db.Column(db.String(64), nullable=True)
    error = db.Column(db.String(255), nullable=True)

    __table_args__ = (db.Index("ix_alert_deliveries_due", "status", "next_attempt_at"),)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "event_id": self.event_id, "rule_id": self.rule_id,
            "rule_name": self.rule_name, "channel_id": self.channel_id, "channel_type": self.channel_type,
            "status": self.status, "reason": self.reason, "attempts": self.attempts,
            "created_at": self.created_at.isoformat() + "Z",
            "sent_at": self.sent_at.isoformat() + "Z" if self.sent_at else None,
            "latency_s": self.latency_s, "send_ms": self.send_ms, "error": self.error,
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, nullable=True)
    action = db.Column(db.String(64), nullable=False)
    detail = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "user_id": self.user_id,
            "action": self.action,
            "detail": self.detail,
            "created_at": self.created_at.isoformat() + "Z",
        }


class PosException(db.Model):
    """Imported POS/billing exception (void, discount, no-sale drawer) matched to video events."""

    __tablename__ = "pos_exceptions"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    external_ref = db.Column(db.String(64), nullable=False)
    exception_type = db.Column(db.String(32), nullable=False)  # void | discount | no_sale_drawer | refund
    amount_rupees = db.Column(db.Float, nullable=False, default=0.0)
    occurred_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    matched_event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="SET NULL"), nullable=True)
    review_status = db.Column(db.String(24), nullable=False, default="pending_review")  # pending_review | confirmed | dismissed
    review_notes = db.Column(db.String(255), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # Phase 9: where the item came from, why it needs a look, and what the cameras showed.
    source = db.Column(db.String(16), nullable=False, default="pos", server_default="pos")  # pos | gate
    flag_rule = db.Column(db.String(40), nullable=True)  # null = the video explains it; otherwise the rule that flagged it
    check_state = db.Column(db.String(16), nullable=True)  # flagged | explained | no_video
    evidence_json = db.Column(db.JSON, nullable=True)
    reviewed_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    import_batch = db.Column(db.String(32), nullable=True, index=True)

    matched_event = db.relationship("Event")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "camera_id": self.camera_id,
            "external_ref": self.external_ref,
            "exception_type": self.exception_type,
            "amount_rupees": self.amount_rupees,
            "occurred_at": self.occurred_at.isoformat() + "Z",
            "matched_event_id": self.matched_event_id,
            "review_status": self.review_status,
            "review_notes": self.review_notes or "",
            "reviewed_at": self.reviewed_at.isoformat() + "Z" if self.reviewed_at else None,
            "matched_snapshot_url": (
                f"/api/storage/{self.matched_event.snapshot_path}"
                if self.matched_event and self.matched_event.snapshot_path
                else None
            ),
            "source": self.source or "pos",
            "flag_rule": self.flag_rule,
            "check_state": self.check_state,
            "evidence": self.evidence_json or {},
            "reviewed_by_user_id": self.reviewed_by_user_id,
            "import_batch": self.import_batch,
        }


class GateRegisterEntry(db.Model):
    """One line of the gate register (the guard's vehicle log), imported or typed, to compare with the gate camera."""

    __tablename__ = "gate_register_entries"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    occurred_at = db.Column(db.DateTime, nullable=False, index=True)  # UTC
    direction = db.Column(db.String(8), nullable=False, default="in")  # in | out
    vehicle = db.Column(db.String(40), nullable=True)  # as written in the register; never read from video
    note = db.Column(db.String(120), nullable=True)
    import_batch = db.Column(db.String(32), nullable=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "site_id": self.site_id,
            "occurred_at": self.occurred_at.isoformat() + "Z",
            "direction": self.direction,
            "vehicle": self.vehicle or "",
            "note": self.note or "",
            "import_batch": self.import_batch,
        }


class VehicleListEntry(db.Model):
    """A plate the owner put on a list: known (staff, suppliers) or watch (tell me when it comes)."""

    __tablename__ = "vehicle_list_entries"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plate = db.Column(db.String(16), nullable=False)  # normalised: letters and digits only
    list_type = db.Column(db.String(8), nullable=False, default="known")  # known | watch
    label = db.Column(db.String(80), nullable=True)
    note = db.Column(db.String(160), nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.UniqueConstraint("organization_id", "plate", name="uq_vehicle_list_org_plate"),)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "plate": self.plate, "list_type": self.list_type, "label": self.label or "",
                "note": self.note or "", "created_at": self.created_at.isoformat() + "Z"}


class SearchFeedback(db.Model):
    """The owner's mark on one search result: was this event what the question asked for?"""

    __tablename__ = "search_feedback"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    query_text = db.Column(db.String(200), nullable=False)  # lower-cased, spaces collapsed
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    relevant = db.Column(db.Boolean, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.UniqueConstraint("organization_id", "query_text", "event_id", name="uq_search_feedback"),)


class EventPicture(db.Model):
    """What an alert photo shows, for searching in photos (picture_search.py). Made again from the photo at any time."""

    __tablename__ = "event_pictures"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    model = db.Column(db.String(48), nullable=False)  # edge_core.picture_index.MODEL_NAME that made it
    vectors = db.Column(db.LargeBinary(65535), nullable=True)  # float16, one row per part; None = photo unreadable
    text_read = db.Column(db.Text, nullable=False, default="")  # one line of text per line
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.UniqueConstraint("event_id", name="uq_event_pictures_event"),)


class SpotCheck(db.Model):
    """Scheduled or on-demand AI SOP compliance check (open on time, shutters down, counter staffed)."""

    __tablename__ = "spot_checks"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    check_name = db.Column(db.String(120), nullable=False)
    expected_state = db.Column(db.String(24), nullable=False, default="open")  # open | closed | staffed
    status = db.Column(db.String(16), nullable=False, default="pass")  # pass | fail
    brightness = db.Column(db.Float, nullable=True)
    detail = db.Column(db.String(255), nullable=False)
    snapshot_path = db.Column(db.String(255), nullable=True)
    checked_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "camera_id": self.camera_id,
            "check_name": self.check_name,
            "expected_state": self.expected_state,
            "status": self.status,
            "brightness": self.brightness,
            "detail": self.detail,
            "snapshot_url": f"/api/storage/{self.snapshot_path}" if self.snapshot_path else None,
            "checked_at": self.checked_at.isoformat() + "Z",
        }


class InstallerToken(db.Model):
    """One-QR installer onboarding token for dealer/partner camera setup & handoff."""

    __tablename__ = "installer_tokens"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token = db.Column(db.String(64), nullable=False, unique=True)
    installer_name = db.Column(db.String(120), nullable=False)
    commission_pct = db.Column(db.Float, nullable=False, default=20.0)
    claimed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "token": self.token,
            "installer_name": self.installer_name,
            "commission_pct": self.commission_pct,
            "claimed": self.claimed,
            "created_at": self.created_at.isoformat() + "Z",
        }


class CustomRule(db.Model):
    """User-defined business rule & KPI tracker so any MSME or MNC can add custom features."""

    __tablename__ = "custom_rules"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False)
    kpi_label = db.Column(db.String(120), nullable=False)
    trigger_type = db.Column(db.String(32), nullable=False, default="intrusion")  # intrusion | line | count | ppe | motion
    severity = db.Column(db.String(16), nullable=False, default="medium")
    rupee_impact = db.Column(db.Integer, nullable=False, default=100)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "kpi_label": self.kpi_label,
            "trigger_type": self.trigger_type,
            "severity": self.severity,
            "rupee_impact": self.rupee_impact,
            "enabled": self.enabled,
            "created_at": self.created_at.isoformat() + "Z",
        }


class IncidentCase(db.Model):
    """Tracked incident case workflow (open -> assigned -> resolved) for MSME & MNC operations."""

    __tablename__ = "incident_cases"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="open")  # open | assigned | resolved
    priority = db.Column(db.String(16), nullable=False, default="medium")  # low | medium | high
    assigned_to = db.Column(db.String(120), nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "event_id": self.event_id,
            "title": self.title,
            "status": self.status,
            "priority": self.priority,
            "assigned_to": self.assigned_to or "",
            "resolution_notes": self.resolution_notes or "",
            "created_at": self.created_at.isoformat() + "Z",
            "updated_at": self.updated_at.isoformat() + "Z",
        }


class OperationalRule(db.Model):
    """Explicit owner-approved threshold for one camera and measurable metric."""
    __tablename__ = "operational_rules"
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement = db.Column(db.String(300), nullable=False)
    metric = db.Column(db.String(48), nullable=False)
    threshold = db.Column(db.Float, nullable=False)
    cooldown_seconds = db.Column(db.Integer, nullable=False, default=120)
    active = db.Column(db.Boolean, nullable=False, default=True)
    last_alert_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {"id": self.id, "camera_id": self.camera_id, "requirement": self.requirement, "metric": self.metric,
                "threshold": self.threshold, "cooldown_seconds": self.cooldown_seconds, "active": self.active,
                "last_alert_at": self.last_alert_at.isoformat() + "Z" if self.last_alert_at else None}


class DeliveredOrder(db.Model):
    """Order timestamps supplied by the business POS/KDS, never inferred from video."""
    __tablename__ = "delivered_orders"
    __table_args__ = (db.UniqueConstraint("organization_id", "site_id", "order_id", name="uq_delivered_order_site"),)
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = db.Column(db.String(100), nullable=False)
    accepted_at = db.Column(db.DateTime, nullable=False)
    delivered_at = db.Column(db.DateTime, nullable=False, index=True)
    imported_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class StaffMember(db.Model):
    """Opt-in staff roster entry (badge/QR/roster only; no face recognition or efficiency scores)."""
    __tablename__ = "staff_members"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    badge_code = db.Column(db.String(64), nullable=False)
    assigned_zone_type = db.Column(db.String(32), nullable=False, default="counter")
    consent_granted = db.Column(db.Boolean, nullable=False, default=False)
    consent_recorded_at = db.Column(db.DateTime, nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # Phase 9: how consent was given, by whom it was recorded, which notice they saw, and withdrawal.
    consent_method = db.Column(db.String(24), nullable=True)  # signed_form | verbal_witnessed | own_phone
    consent_recorded_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    consent_notice_version = db.Column(db.String(16), nullable=True)
    consent_language = db.Column(db.String(8), nullable=True)
    consent_withdrawn_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "name": self.name,
            "badge_code": self.badge_code,
            "assigned_zone_type": self.assigned_zone_type,
            "consent_granted": self.consent_granted,
            "consent_recorded_at": self.consent_recorded_at.isoformat() + "Z" if self.consent_recorded_at else None,
            "consent_method": self.consent_method,
            "consent_notice_version": self.consent_notice_version,
            "consent_language": self.consent_language,
            "consent_withdrawn_at": self.consent_withdrawn_at.isoformat() + "Z" if self.consent_withdrawn_at else None,
            "active": self.active,
        }


class ShiftCheckIn(db.Model):
    """Badge / QR / roster shift check-in and check-out record."""
    __tablename__ = "shift_check_ins"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    staff_id = db.Column(db.Integer, db.ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=False, index=True)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    camera_id = db.Column(db.Integer, db.ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    method = db.Column(db.String(24), nullable=False, default="badge")  # badge | qr | roster
    checked_in_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    checked_out_at = db.Column(db.DateTime, nullable=True)

    staff = db.relationship("StaffMember")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "staff_id": self.staff_id,
            "staff_name": self.staff.name if self.staff else None,
            "badge_code": self.staff.badge_code if self.staff else None,
            "site_id": self.site_id,
            "camera_id": self.camera_id,
            "method": self.method,
            "checked_in_at": self.checked_in_at.isoformat() + "Z",
            "checked_out_at": self.checked_out_at.isoformat() + "Z" if self.checked_out_at else None,
        }


class ApiKey(db.Model):
    """Phase 11: a key for the public read-only API. Only a SHA-256 of the secret is stored; it is shown once."""

    __tablename__ = "api_keys"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(80), nullable=False)
    prefix = db.Column(db.String(16), nullable=False, unique=True, index=True)  # public part, shown in lists
    key_hash = db.Column(db.String(64), nullable=False)
    scopes = db.Column(db.JSON, nullable=False, default=list)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_used_at = db.Column(db.DateTime, nullable=True)
    revoked_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "prefix": self.prefix, "scopes": list(self.scopes or []),
                "created_at": self.created_at.isoformat() + "Z",
                "last_used_at": self.last_used_at.isoformat() + "Z" if self.last_used_at else None,
                "revoked": self.revoked_at is not None}


class WebhookEndpoint(db.Model):
    """Phase 11: an address that receives signed event notices. The signing secret is stored encrypted."""

    __tablename__ = "webhook_endpoints"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url = db.Column(db.String(500), nullable=False)
    secret_encrypted = db.Column(db.Text, nullable=False)
    event_types = db.Column(db.JSON, nullable=False, default=list)  # empty = every event type
    min_severity = db.Column(db.String(16), nullable=False, default="low")
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "url": self.url, "event_types": list(self.event_types or []),
                "min_severity": self.min_severity, "active": bool(self.active),
                "created_at": self.created_at.isoformat() + "Z"}


class WebhookDelivery(db.Model):
    """Phase 11: one attempt series to send one event to one webhook address, with every result recorded."""

    __tablename__ = "webhook_deliveries"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    endpoint_id = db.Column(db.Integer, db.ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), nullable=False,
                            index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=True)
    kind = db.Column(db.String(16), nullable=False, default="event")  # event | test
    status = db.Column(db.String(16), nullable=False, default="pending")  # pending | delivered | failed
    attempts = db.Column(db.Integer, nullable=False, default=0)
    last_status_code = db.Column(db.Integer, nullable=True)
    last_error = db.Column(db.String(255), nullable=True)
    next_attempt_at = db.Column(db.DateTime, nullable=True, index=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        iso = lambda d: d.isoformat() + "Z" if d else None  # noqa: E731
        return {"id": self.id, "endpoint_id": self.endpoint_id, "event_id": self.event_id, "kind": self.kind,
                "status": self.status, "attempts": self.attempts, "last_status_code": self.last_status_code,
                "last_error": self.last_error, "next_attempt_at": iso(self.next_attempt_at),
                "delivered_at": iso(self.delivered_at), "created_at": iso(self.created_at)}


class Subscription(db.Model):
    """Phase 12: the shop's Razorpay subscription. Razorpay is the source of truth; this row mirrors it from
    webhooks, keyed by OUR stored subscription id (never by ids or notes a request supplies)."""

    __tablename__ = "subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    razorpay_subscription_id = db.Column(db.String(64), nullable=False, unique=True)
    plan_key = db.Column(db.String(48), nullable=False)
    razorpay_plan_id = db.Column(db.String(64), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)  # cameras paid for
    status = db.Column(db.String(24), nullable=False, default="created")
    current_start = db.Column(db.DateTime, nullable=True)
    current_end = db.Column(db.DateTime, nullable=True)
    short_url = db.Column(db.String(255), nullable=True)
    last_event_at = db.Column(db.BigInteger, nullable=True)  # Razorpay's created_at of the newest event applied
    created_by_user_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict[str, Any]:
        iso = lambda d: d.isoformat() + "Z" if d else None  # noqa: E731
        return {"id": self.id, "razorpay_subscription_id": self.razorpay_subscription_id, "plan_key": self.plan_key,
                "quantity": self.quantity, "status": self.status, "current_start": iso(self.current_start),
                "current_end": iso(self.current_end), "short_url": self.short_url,
                "created_at": iso(self.created_at), "updated_at": iso(self.updated_at)}


class BillingEvent(db.Model):
    """Phase 12: each Razorpay webhook applied once (x-razorpay-event-id), so retries and duplicates change nothing."""

    __tablename__ = "billing_events"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    razorpay_event_id = db.Column(db.String(64), nullable=False, unique=True)
    event = db.Column(db.String(48), nullable=False)
    razorpay_subscription_id = db.Column(db.String(64), nullable=True)
    applied = db.Column(db.Boolean, nullable=False, default=True)  # false: older than what is already applied
    received_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class PilotEnrollment(db.Model):
    """Phase 13: a shop taking part in a pilot. While one is active, the app records which days each login used it
    (pilot_activity); the owner's pilot report is built from this window. ``shop_code`` stands in for the shop's
    name in that report."""

    __tablename__ = "pilot_enrollments"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shop_code = db.Column(db.String(16), nullable=False, unique=True)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    planned_days = db.Column(db.Integer, nullable=False)
    ended_at = db.Column(db.DateTime, nullable=True)
    consent_version = db.Column(db.String(16), nullable=False)
    consented_by_user_id = db.Column(db.Integer, nullable=True)

    def to_dict(self) -> dict[str, Any]:
        iso = lambda d: d.isoformat() + "Z" if d else None  # noqa: E731
        return {"id": self.id, "shop_code": self.shop_code, "started_at": iso(self.started_at),
                "planned_days": self.planned_days, "ended_at": iso(self.ended_at),
                "consent_version": self.consent_version}


class PilotCheckin(db.Model):
    """Phase 13: the owner's or manager's answers to the weekly pilot questions."""

    __tablename__ = "pilot_checkins"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enrollment_id = db.Column(db.Integer, db.ForeignKey("pilot_enrollments.id", ondelete="CASCADE"), nullable=False,
                              index=True)
    user_id = db.Column(db.Integer, nullable=True)
    usefulness = db.Column(db.Integer, nullable=False)  # 1 (not useful) .. 5 (very useful)
    would_pay = db.Column(db.String(8), nullable=False)  # yes | maybe | no
    monthly_price_inr = db.Column(db.Integer, nullable=True)  # typed by the owner; never filled in for them
    comment = db.Column(db.String(1000), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "usefulness": self.usefulness, "would_pay": self.would_pay,
                "monthly_price_inr": self.monthly_price_inr, "comment": self.comment,
                "created_at": self.created_at.isoformat() + "Z"}


class PilotActivity(db.Model):
    """Phase 13: one row per login, shop-local day and part of the app used, only while the shop's pilot is active.
    No pages, times of day or contents are kept."""

    __tablename__ = "pilot_activity"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, nullable=False)
    day = db.Column(db.Date, nullable=False)
    feature_id = db.Column(db.String(48), nullable=False)

    __table_args__ = (db.UniqueConstraint("organization_id", "user_id", "day", "feature_id",
                                          name="uq_pilot_activity"),)
