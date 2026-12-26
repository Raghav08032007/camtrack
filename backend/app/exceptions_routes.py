"""Phase 9 API: bill (POS) and gate checks for the owner to review.

Only the owner and managers can see or change these: they mention bills, vehicles and, through shifts,
staff. Nothing here accuses anyone; each item is "needs a look", with the rule that listed it and the
camera numbers behind it, and the owner's mark is the only judgement.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import exceptions_check as xc
from backend.app.extensions import db
from backend.app.models import AuditLog, GateRegisterEntry, PosException, Site

exceptions_bp = Blueprint("exceptions", __name__, url_prefix="/api/exceptions")
MAX_ROWS = 5000
VERDICTS = {"real_problem": "confirmed", "nothing_wrong": "dismissed", "pending": "pending_review"}


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _user_id() -> Optional[int]:
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def can_review() -> bool:
    return str(get_jwt().get("role") or "") in ("owner", "manager")


def _forbidden():
    return jsonify({"error": "Only the owner or a manager can see and review bill and gate checks"}), 403


def _site(org_id: int, site_id: Any, cameras_for=None) -> tuple[Optional[Site], Optional[str]]:
    """The site to check. Without a site_id: the only site, or the only site with the right camera
    (counter or gate). Never a silent guess between shops: several candidates means the owner chooses."""
    q = Site.query.filter_by(organization_id=org_id)
    if site_id not in (None, ""):
        try:
            site = q.filter_by(id=int(site_id)).first()
        except (TypeError, ValueError):
            site = None
        return site, None if site else "Site not found in organization"
    sites = q.order_by(Site.id).all()
    if len(sites) <= 1:
        return (sites[0], None) if sites else (None, "Site not found in organization")
    ready = [s for s in sites if cameras_for and cameras_for(org_id, s.id)]
    if len(ready) == 1:
        return ready[0], None
    names = ", ".join(s.name for s in (ready or sites))
    return None, f"Choose which site this file is for (site_id): {names}"


def _num(payload: dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(payload.get(key, default) if payload.get(key) not in (None, "") else default)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if not lo <= v <= hi:
        raise ValueError(f"{key} must be between {lo:g} and {hi:g}")
    return v


def _records_to_csv(records: list[dict[str, Any]]) -> str:
    """The older JSON import shape (receipt_id, exception_type, amount_rupees, occurred_at) as CSV text."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["receipt_id", "occurred_at", "exception_type", "amount_rupees", "discount_pct"])
    w.writeheader()
    for r in records:
        if isinstance(r, dict):
            w.writerow({"receipt_id": r.get("receipt_id") or r.get("external_ref") or "",
                        "occurred_at": r.get("occurred_at") or "", "exception_type": r.get("exception_type") or "",
                        "amount_rupees": r.get("amount_rupees") if r.get("amount_rupees") is not None else "",
                        "discount_pct": r.get("discount_pct") if r.get("discount_pct") is not None else ""})
    return buf.getvalue()


def import_pos(org_id: int, user_id: Optional[int], payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Read a POS export, check each bill against the counter cameras, and keep what needs a look."""
    site, why = _site(org_id, payload.get("site_id"), xc.counter_cameras)
    if not site:
        return {"error": why}, 404 if "not found" in why else 400
    if payload.get("csv_text"):
        text = str(payload["csv_text"])
    elif isinstance(payload.get("exceptions"), list):
        text = _records_to_csv(payload["exceptions"])
    else:
        return {"error": "Provide csv_text (the POS export) or an exceptions list"}, 400
    try:
        offset = _num(payload, "clock_offset_seconds", 0, -86400, 86400)
        window = _num(payload, "window_seconds", xc.DEFAULT_WINDOW_SECONDS, 30, 900)
        limit = _num(payload, "discount_pct", xc.DEFAULT_DISCOUNT_PCT, 1, 100)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    mapping = payload.get("mapping") if isinstance(payload.get("mapping"), dict) else None
    rows, errors, cols = xc.parse_pos_csv(text, xc.site_zone(site.timezone), mapping, offset)
    if len(rows) > MAX_ROWS:
        return {"error": f"At most {MAX_ROWS} bills per import; split the export by day"}, 400
    cams = xc.counter_cameras(org_id, site.id)
    batch = uuid.uuid4().hex[:12]
    dry = bool(payload.get("dry_run"))
    counts = {"bills": len(rows), "flagged": 0, "explained": 0, "no_video": 0, "kept": 0, "duplicates": 0,
              "sales_not_kept": 0}
    by_rule: dict[str, int] = {}
    kept: list[PosException] = []
    for row in rows:
        ctx = xc.video_context(org_id, cams, row["occurred_at"], window)
        verdict = xc.classify_pos(row, ctx, limit)
        counts[verdict["check_state"]] += 1
        if verdict["flag_rule"]:
            by_rule[verdict["flag_rule"]] = by_rule.get(verdict["flag_rule"], 0) + 1
        if verdict["check_state"] != "flagged" and row["type"] not in xc.REVIEW_TYPES:
            counts["sales_not_kept"] += 1  # an ordinary sale the video agrees with is only counted
            continue
        ref = row["ref"] or f"line-{row['line']}"
        dup = PosException.query.filter_by(organization_id=org_id, site_id=site.id, source="pos", external_ref=ref,
                                           exception_type=row["type"], occurred_at=row["occurred_at"]).first()
        if dup:
            counts["duplicates"] += 1
            continue
        evidence = {"pos": {"ref": ref, "type": row["type"], "amount": row["amount"], "discount": row["discount"],
                            "discount_pct": row["discount_pct"], "time_in_export": row["local_time"],
                            "line": row["line"], "clock_offset_seconds": offset},
                    "video": ctx, "rules_matched": verdict["rules_matched"], "reasons": verdict["reasons"],
                    "settings": {"window_seconds": window, "discount_pct": limit}}
        rec = PosException(organization_id=org_id, site_id=site.id,
                           camera_id=cams[0].id if cams else None, external_ref=ref, exception_type=row["type"],
                           amount_rupees=row["amount"] or 0.0, occurred_at=row["occurred_at"],
                           matched_event_id=ctx["nearest_footage_event_id"], source="pos",
                           flag_rule=verdict["flag_rule"], check_state=verdict["check_state"], evidence_json=evidence,
                           import_batch=batch)
        kept.append(rec)
    counts["kept"] = len(kept)
    result = {"import_batch": None if dry else batch, "dry_run": dry, "site_id": site.id, "counts": counts,
              "flagged_by_rule": by_rule, "errors": errors[:200], "error_count": len(errors),
              "columns": cols, "counter_cameras": [c.name for c in cams],
              "clock_check": xc.clock_check(org_id, cams, rows, window)}
    if dry:
        result["preview"] = [{"ref": r.external_ref, "type": r.exception_type, "flag_rule": r.flag_rule,
                              "check_state": r.check_state, "reasons": (r.evidence_json or {}).get("reasons")}
                             for r in kept[:50]]
        return result, 200
    for rec in kept:
        db.session.add(rec)
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action="IMPORT_POS_EXPORT",
                            detail=f"batch {batch}: {counts['bills']} bills, {counts['flagged']} listed for a look, "
                                   f"{len(errors)} unreadable lines"))
    db.session.commit()
    result["items"] = [r.to_dict() for r in kept[:200]]
    return result, 201


def _summary(org_id: int) -> dict[str, Any]:
    flagged = PosException.query.filter(PosException.organization_id == org_id,
                                        PosException.flag_rule.isnot(None)).all()
    return {"precision_by_rule": xc.precision_by_rule(flagged),
            "needs_a_look": sum(1 for i in flagged if i.review_status == "pending_review"),
            "listed": len(flagged)}


@exceptions_bp.get("")
@jwt_required()
def list_items():
    if not can_review():
        return _forbidden()
    org_id = _org_id()
    q = PosException.query.filter(PosException.organization_id == org_id)
    show = request.args.get("show", "needs_look")
    if show == "needs_look":
        q = q.filter(PosException.flag_rule.isnot(None), PosException.review_status == "pending_review")
    elif show == "listed":
        q = q.filter(PosException.flag_rule.isnot(None))
    elif show != "all":
        return jsonify({"error": "show must be needs_look, listed or all"}), 400
    if request.args.get("source") in ("pos", "gate"):
        q = q.filter(PosException.source == request.args["source"])
    items = q.order_by(PosException.occurred_at.desc()).limit(200).all()
    return jsonify({"items": [i.to_dict() for i in items], "rules": xc.RULES, **_summary(org_id),
                    "policy_note": "Listed for a look, not an accusation. Only your marks decide what was real."})


@exceptions_bp.post("/pos/import")
@jwt_required()
def pos_import():
    if not can_review():
        return _forbidden()
    body, code = import_pos(_org_id(), _user_id(), request.get_json(silent=True) or {})
    return jsonify(body), code


@exceptions_bp.patch("/<int:item_id>/review")
@jwt_required()
def review(item_id: int):
    if not can_review():
        return _forbidden()
    org_id = _org_id()
    rec = PosException.query.filter_by(id=item_id, organization_id=org_id).first()
    if not rec:
        return jsonify({"error": "Not found"}), 404
    payload = request.get_json(silent=True) or {}
    verdict = str(payload.get("verdict") or "").strip().lower()
    if verdict not in VERDICTS:
        return jsonify({"error": "verdict must be real_problem, nothing_wrong or pending"}), 400
    rec.review_status = VERDICTS[verdict]
    rec.review_notes = str(payload.get("note") or "").strip()[:255] or None
    rec.reviewed_at = None if verdict == "pending" else datetime.now(timezone.utc).replace(tzinfo=None)
    rec.reviewed_by_user_id = None if verdict == "pending" else _user_id()
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="REVIEW_CHECK",
                            detail=f"{rec.source} check #{rec.id} ({rec.flag_rule or rec.exception_type}) marked {verdict}"))
    db.session.commit()
    return jsonify({"item": rec.to_dict(), **_summary(org_id)})


def _gate_params(payload: dict[str, Any]) -> tuple[float, float]:
    tol = _num(payload, "tolerance_minutes", xc.DEFAULT_GATE_TOLERANCE_SECONDS / 60, 1, 60) * 60
    merge = _num(payload, "merge_seconds", xc.DEFAULT_GATE_MERGE_SECONDS, 0, 600)
    return tol, merge


def run_gate_check(org_id: int, site: Site, start: datetime, end: datetime, tol: float, merge: float,
                   batch: Optional[str] = None) -> dict[str, Any]:
    """Compare the register with the gate camera for [start, end]. Unreviewed results in the range are replaced;
    items the owner already marked are kept and not listed twice."""
    cams = xc.gate_cameras(org_id, site.id)
    entries = (GateRegisterEntry.query.filter(GateRegisterEntry.organization_id == org_id,
                                              GateRegisterEntry.site_id == site.id,
                                              GateRegisterEntry.occurred_at >= start,
                                              GateRegisterEntry.occurred_at <= end)
               .order_by(GateRegisterEntry.occurred_at).all())
    result = xc.reconcile_gate(org_id, cams, entries, start, end, tol, merge)
    old = PosException.query.filter(PosException.organization_id == org_id, PosException.site_id == site.id,
                                    PosException.source == "gate", PosException.occurred_at >= start,
                                    PosException.occurred_at <= end).all()
    reviewed = {(o.flag_rule, o.occurred_at) for o in old if o.review_status != "pending_review"}
    for o in old:
        if o.review_status == "pending_review":
            db.session.delete(o)
    created = 0
    for it in result["items"]:
        if (it["rule"], it["occurred_at"]) in reviewed:
            continue
        ref = it["vehicle"] or (f"camera event {it['event_id']}" if it["event_id"] else "register entry")
        db.session.add(PosException(
            organization_id=org_id, site_id=site.id, camera_id=it["camera_id"], external_ref=ref[:64],
            exception_type="gate_mismatch", amount_rupees=0.0, occurred_at=it["occurred_at"],
            matched_event_id=it["event_id"], source="gate", flag_rule=it["rule"], check_state=it["check_state"],
            import_batch=batch,
            evidence_json={"gate": {"register_entry_id": it["entry_id"], "vehicle_in_register": it["vehicle"],
                                    "sightings": it.get("sightings"), "cameras": it["cameras"],
                                    "plate_read": it.get("plate_read")},
                           "reasons": it["reasons"], "rules_matched": [it["rule"]] if it["rule"] else [],
                           "settings": {"tolerance_seconds": tol, "merge_seconds": merge}}))
        created += 1
    return {"gate_cameras": [c.name for c in cams], "register_entries": result["register_entries"],
            "camera_visits": result["camera_visits"], "matched": result["matched"],
            "matched_by_plate": result["matched_by_plate"],
            "median_gap_seconds": result["median_gap_seconds"], "items_created": created,
            "flagged": sum(1 for it in result["items"] if it["check_state"] == "flagged"),
            "not_checked": sum(1 for it in result["items"] if it["check_state"] == "no_video")}


@exceptions_bp.post("/gate/register")
@jwt_required()
def gate_register_import():
    """Add gate register lines (a CSV export or typed lines), then compare that time range with the gate camera."""
    if not can_review():
        return _forbidden()
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    site, why = _site(org_id, payload.get("site_id"), xc.gate_cameras)
    if not site:
        return jsonify({"error": why}), 404 if "not found" in why else 400
    try:
        tol, merge = _gate_params(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    tz = xc.site_zone(site.timezone)
    if payload.get("csv_text"):
        rows, errors = xc.parse_gate_csv(str(payload["csv_text"]), tz)
    elif isinstance(payload.get("entries"), list):
        rows, errors = [], []
        for i, e in enumerate(payload["entries"], start=1):
            when = xc.parse_when(str((e or {}).get("time") or ""), tz) if isinstance(e, dict) else None
            if when is None:
                errors.append({"line": i, "error": "Could not read the date and time."})
                continue
            rows.append({"line": i, "occurred_at": when,
                         "direction": "out" if str(e.get("direction") or "").lower() == "out" else "in",
                         "vehicle": str(e.get("vehicle") or "").strip()[:40], "note": str(e.get("note") or "").strip()[:120]})
    else:
        return jsonify({"error": "Provide csv_text (the gate register) or an entries list"}), 400
    if len(rows) > MAX_ROWS:
        return jsonify({"error": f"At most {MAX_ROWS} lines per import"}), 400
    batch = uuid.uuid4().hex[:12]
    added = 0
    for r in rows:
        if GateRegisterEntry.query.filter_by(organization_id=org_id, site_id=site.id, occurred_at=r["occurred_at"],
                                             vehicle=r["vehicle"] or None).first():
            continue
        db.session.add(GateRegisterEntry(organization_id=org_id, site_id=site.id, occurred_at=r["occurred_at"],
                                         direction=r["direction"], vehicle=r["vehicle"] or None,
                                         note=r["note"] or None, import_batch=batch))
        added += 1
    db.session.flush()
    check = None
    if rows:
        start = min(r["occurred_at"] for r in rows) - timedelta(minutes=30)
        end = max(r["occurred_at"] for r in rows) + timedelta(minutes=30)
        check = run_gate_check(org_id, site, start, end, tol, merge, batch)
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="IMPORT_GATE_REGISTER",
                            detail=f"batch {batch}: {added} register lines added, {len(errors)} unreadable"))
    db.session.commit()
    return jsonify({"import_batch": batch, "added": added, "lines": len(rows), "errors": errors[:200],
                    "error_count": len(errors), "check": check, **_summary(org_id)}), 201


@exceptions_bp.post("/gate/check")
@jwt_required()
def gate_check():
    """Run the gate comparison again for a time range, for example after the camera's events have arrived."""
    if not can_review():
        return _forbidden()
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    site, why = _site(org_id, payload.get("site_id"), xc.gate_cameras)
    if not site:
        return jsonify({"error": why}), 404 if "not found" in why else 400
    try:
        tol, merge = _gate_params(payload)
        start = datetime.fromisoformat(str(payload.get("from") or "").replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(payload.get("to") or "").replace("Z", "+00:00"))
    except ValueError as exc:
        return jsonify({"error": str(exc) if "must" in str(exc) else "from and to must be ISO date-times"}), 400
    start = start.astimezone(timezone.utc).replace(tzinfo=None) if start.tzinfo else start
    end = end.astimezone(timezone.utc).replace(tzinfo=None) if end.tzinfo else end
    if not start < end or end - start > timedelta(days=31):
        return jsonify({"error": "from must be before to, at most 31 days apart"}), 400
    check = run_gate_check(org_id, site, start, end, tol, merge)
    db.session.commit()
    return jsonify({"check": check, **_summary(org_id)})


@exceptions_bp.get("/gate/register")
@jwt_required()
def gate_register_list():
    if not can_review():
        return _forbidden()
    org_id = _org_id()
    rows = (GateRegisterEntry.query.filter_by(organization_id=org_id)
            .order_by(GateRegisterEntry.occurred_at.desc()).limit(200).all())
    return jsonify({"entries": [r.to_dict() for r in rows]})


def summary_for_assistant(org_id: int) -> dict[str, Any]:
    """Counts only, for the assistant and the Today page: no bill details, no names."""
    s = _summary(org_id)
    return {"needs_a_look": s["needs_a_look"], "listed": s["listed"],
            "by_rule": {k: {"label": v["label"], "listed": v["listed"], "not_reviewed": v["not_reviewed"],
                            "precision": v["precision"], "reviewed": v["real_problem"] + v["nothing_wrong"]}
                        for k, v in s["precision_by_rule"].items() if v["listed"]}}

