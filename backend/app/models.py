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
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "business_type": self.business_type,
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
    mfa_secret = db.Column(db.String(64), nullable=True)   # TOTP secret (None = MFA disabled)
    mfa_enabled = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "email": self.email,
            "name": self.name,
            "role": self.role,
            "created_at": self.created_at.isoformat() + "Z",
        }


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
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "site_id": self.site_id,
            "name": self.name,
            "last_heartbeat_at": self.last_heartbeat_at.isoformat() + "Z" if self.last_heartbeat_at else None,
            "created_at": self.created_at.isoformat() + "Z",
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
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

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
            "created_at": self.created_at.isoformat() + "Z",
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
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "type": self.type,
            "config_json": safe_cfg,
            "min_severity": self.min_severity,
            "enabled": self.enabled,
            "created_at": self.created_at.isoformat() + "Z",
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
        }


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
