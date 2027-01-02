"""Privacy controls (Phase 12): automatic footage retention, deleting footage on request, a copy of all the
shop's data, and closing the account.

What the server keeps for a shop: database rows (every table carries organization_id) and files under
``org_<id>/`` in STORAGE_DIR (alert photos and clips, footage pulled for viewing, spot-check photos).
Continuous recordings stay on the shop's own PC and follow the same retention there (edge-agent/recorder.py).

Routes (owner only, see roles.py):
  GET  /api/privacy/summary         what is kept and for how long
  GET  /api/privacy/export          every row as JSON, without passwords, keys or secrets
  POST /api/privacy/delete-footage  delete alert photos and clips for a time window, optionally one camera
  POST /api/privacy/close-account   delete the organisation, its users, its rows and its files
  GET  /api/audit-logs              (routes.py) who changed what; paged here for the Settings screen

This is engineering, not legal advice: docs/PRIVACY.md is a draft that needs a lawyer's review (DPDP Act).
"""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from flask import Blueprint, Flask, Response, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from werkzeug.security import check_password_hash

from backend.app import picture_search
from backend.app.extensions import db
from backend.app.models import AuditLog, Event, Organization, User

privacy_bp = Blueprint("privacy", __name__, url_prefix="/api/privacy")

# Column names never put in an export: they are credentials or keys, not the shop's information.
_HIDDEN = ("password", "secret", "hash", "encrypted", "token", "mfa_last_step")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _audit(org_id: int, user_id: Optional[int], action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action=action, detail=detail[:255]))


# -- retention ----------------------------------------------------------------------------------------------------
def _clear_missing_files(org_id: int) -> int:
    """Events whose photo or clip file is gone (deleted by retention) stop pointing at it."""
    storage = current_app.config["STORAGE"]
    cleared = 0
    rows = Event.query.filter(Event.organization_id == org_id,
                              (Event.snapshot_path.isnot(None)) | (Event.clip_path.isnot(None))).all()
    for e in rows:
        for attr in ("snapshot_path", "clip_path"):
            key = getattr(e, attr)
            try:
                gone = bool(key) and not storage.exists(key)
            except ValueError:
                gone = True
            if gone:
                setattr(e, attr, None)
                cleared += 1
    picture_search.forget_deleted(org_id)
    return cleared


def apply_retention(org: Organization, now_ts: Optional[float] = None) -> dict[str, int]:
    """Delete this shop's stored files older than its retention days, or past its size cap (oldest first)."""
    storage = current_app.config["STORAGE"]
    result = storage.enforce_retention(f"org_{org.id}", max_bytes=int(org.max_storage_gb * 1024 ** 3),
                                       retention_days=org.retention_days, now_ts=now_ts)
    result["events_updated"] = _clear_missing_files(org.id) if result.get("deleted_files") else 0
    if result.get("deleted_files"):
        _audit(org.id, None, "RETENTION_SWEEP",
               f"Deleted {result['deleted_files']} file(s) past {org.retention_days} days / {org.max_storage_gb:g} GB")
    return result


def run_retention_all(app: Flask) -> int:
    """Scheduled job: apply every shop's retention. Returns the number of files deleted."""
    deleted = 0
    with app.app_context():
        for org in Organization.query.all():
            try:
                deleted += apply_retention(org).get("deleted_files", 0)
                db.session.commit()
            except Exception:  # one shop's disk problem must not stop the others
                db.session.rollback()
                app.logger.exception("retention sweep failed for org %s", org.id)
    return deleted


# -- delete footage on request -----------------------------------------------------------------------------------
def _parse_when(value: Any, org: Organization) -> datetime:
    """ISO time; a time without a zone is the shop's local time. Returns naive UTC."""
    from backend.app.alerts import org_zone

    text = str(value or "").strip()
    if not text:
        raise ValueError("start and end are required (ISO date-time, shop's local time unless a zone is given)")
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=org_zone(org))
    return when.astimezone(timezone.utc).replace(tzinfo=None)


def delete_footage(org_id: int, user_id: Optional[int], start: datetime, end: datetime,
                   camera_id: Optional[int] = None) -> dict[str, int]:
    """Delete the photos and clips of events in [start, end), keep the event rows (counts stay right)."""
    storage = current_app.config["STORAGE"]
    q = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= start, Event.occurred_at < end)
    if camera_id is not None:
        q = q.filter(Event.camera_id == camera_id)
    files = events = 0
    for e in q.all():
        touched = False
        for attr in ("snapshot_path", "clip_path"):
            key = getattr(e, attr)
            if not key:
                continue
            if key.startswith(f"org_{org_id}/"):
                try:
                    path = storage.get_path(key)
                    if path.is_file():
                        path.unlink()
                        files += 1
                except (ValueError, OSError):
                    pass
            setattr(e, attr, None)
            touched = True
        events += touched
    picture_search.forget_deleted(org_id)
    where = f"camera #{camera_id}" if camera_id is not None else "all cameras"
    _audit(org_id, user_id, "FOOTAGE_DELETED",
           f"{files} file(s) from {events} event(s), {where}, {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC")
    return {"deleted_files": files, "events_updated": events}


# -- export ------------------------------------------------------------------------------------------------------
def _plain(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return None
    return value


def export_org(org_id: int) -> dict[str, Any]:
    """Every row the shop owns, table by table, minus credentials; plus the list of its stored files."""
    out: dict[str, Any] = {"exported_at": _now().isoformat() + "Z", "organization_id": org_id, "tables": {},
                           "hidden_columns": "passwords, keys, secrets and tokens are left out"}
    for table in db.metadata.sorted_tables:
        key_col = table.c.id if table.name == "organizations" else table.c.get("organization_id")
        if key_col is None:
            continue
        cols = [c for c in table.c if not any(h in c.name for h in _HIDDEN)]
        rows = db.session.execute(db.select(*cols).where(key_col == org_id)).mappings().all()
        out["tables"][table.name] = [{k: _plain(v) for k, v in r.items()} for r in rows]
    root = current_app.config["STORAGE"].get_path(f"org_{org_id}")
    out["stored_files"] = sorted(str(p.relative_to(root.parent)).replace("\\", "/")
                                 for p in root.rglob("*") if p.is_file()) if root.exists() else []
    return out


# -- close the account -------------------------------------------------------------------------------------------
def close_account(org_id: int) -> dict[str, int]:
    """Delete every row of every table for this organisation (children first), the organisation, and its files."""
    counts: dict[str, int] = {}
    for table in reversed(db.metadata.sorted_tables):
        if table.name == "organizations" or "organization_id" not in table.c:
            continue
        res = db.session.execute(table.delete().where(table.c.organization_id == org_id))
        if res.rowcount:
            counts[table.name] = res.rowcount
    db.session.execute(Organization.__table__.delete().where(Organization.id == org_id))
    db.session.commit()
    from backend.app.pilot import forget_org

    forget_org(org_id)  # its pilot ended with it; never record use against a reused id
    root = current_app.config["STORAGE"].get_path(f"org_{org_id}")
    files = sum(1 for p in root.rglob("*") if p.is_file()) if root.exists() else 0
    shutil.rmtree(root, ignore_errors=True)
    counts["files"] = files
    return counts


# -- routes ------------------------------------------------------------------------------------------------------
@privacy_bp.get("/summary")
@jwt_required()
def summary():
    org = db.session.get(Organization, _org_id())
    root = current_app.config["STORAGE"].get_path(f"org_{org.id}")
    files = [p for p in root.rglob("*") if p.is_file()] if root.exists() else []
    return jsonify({
        "retention_days": org.retention_days,
        "max_storage_gb": org.max_storage_gb,
        "stored_files": len(files),
        "stored_mb": round(sum(p.stat().st_size for p in files) / 1024 ** 2, 2),
        "events_with_footage": Event.query.filter(Event.organization_id == org.id,
                                                  (Event.snapshot_path.isnot(None)) | (Event.clip_path.isnot(None))).count(),
        "face_blur_default": bool(org.privacy_blur_default),
        "cloud_ai_opt_in": bool(org.cloud_ai_opt_in),
        "where": "Alert photos and clips on this server; continuous recordings only on the shop's own PC.",
    })


@privacy_bp.get("/export")
@jwt_required()
def export_data():
    org_id = _org_id()
    import json

    body = json.dumps(export_org(org_id), ensure_ascii=False, indent=1)
    _audit(org_id, int(get_jwt_identity()), "DATA_EXPORTED", "full data export downloaded")
    db.session.commit()
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": f"attachment; filename=camtrack_export_org{org_id}.json"})


@privacy_bp.post("/delete-footage")
@jwt_required()
def delete_footage_route():
    org = db.session.get(Organization, _org_id())
    p = request.get_json(silent=True) or {}
    try:
        start, end = _parse_when(p.get("start"), org), _parse_when(p.get("end"), org)
    except ValueError as exc:
        return jsonify({"error": str(exc) if "required" in str(exc) else "start and end must be ISO date-times"}), 400
    if end <= start:
        return jsonify({"error": "end must be after start"}), 400
    camera_id = p.get("camera_id")
    if camera_id not in (None, ""):
        from backend.app.models import Camera

        try:
            camera_id = int(camera_id)
        except (TypeError, ValueError):
            return jsonify({"error": "camera_id must be a number"}), 400
        if not Camera.query.filter_by(id=camera_id, organization_id=org.id).first():
            return jsonify({"error": "Camera not found"}), 404
    else:
        camera_id = None
    result = delete_footage(org.id, int(get_jwt_identity()), start, end, camera_id)
    db.session.commit()
    return jsonify(result)


@privacy_bp.post("/close-account")
@jwt_required()
def close_account_route():
    """Needs the owner's password and the shop's exact name. Cannot be undone."""
    org = db.session.get(Organization, _org_id())
    user = db.session.get(User, int(get_jwt_identity()))
    p = request.get_json(silent=True) or {}
    if not user or not check_password_hash(user.password_hash, str(p.get("password") or "")):
        return jsonify({"error": "Wrong password", "reason_code": "PASSWORD_WRONG"}), 401
    if str(p.get("confirm_name") or "").strip() != org.name:
        return jsonify({"error": "Type the shop's name exactly to confirm", "reason_code": "CONFIRM_NAME"}), 400
    org_id, user_id = org.id, user.id  # the rows are gone after this
    counts = close_account(org_id)
    current_app.logger.warning("organisation %s closed by user %s: %s", org_id, user_id, counts)
    return jsonify({"closed": True, "deleted": counts})


def schedule(bg_scheduler: Any, app: Flask) -> None:
    bg_scheduler.add_job(func=run_retention_all, args=[app], trigger="interval",
                         minutes=int(app.config.get("RETENTION_SWEEP_MINUTES", 60)), id="retention_sweep",
                         replace_existing=True, next_run_time=datetime.now() + timedelta(minutes=2))
