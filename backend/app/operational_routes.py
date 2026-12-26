"""Tenant-scoped business operational monitoring and rule configuration."""
from datetime import timedelta
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required
from backend.app.validation import id_arg, int_arg
from backend.app.validation import parse_id
from backend.app.extensions import db
from backend.app.models import Camera, Event, OperationalRule, Zone, utcnow
from backend.app.camera_status import set_camera_status
from backend.app.operational_logic import (
    METRICS,
    FLOW_TYPES,
    correlate_orders_with_observations,
    evaluate_rules,
    live_flow,
    propose_rule_from_text,
    suggest_rule_tuning,
    valid_number,
)

operational_bp = Blueprint("operational", __name__, url_prefix="/api/operational")


def org_id():
    return int(get_jwt()["org_id"])


def can_manage():
    return get_jwt().get("role") in {"owner", "manager"}


@operational_bp.get("/rules")
@jwt_required()
def rules():
    return jsonify({"metrics": METRICS, "rules": [r.to_dict() for r in OperationalRule.query.filter_by(organization_id=org_id()).all()]})


@operational_bp.post("/rules")
@jwt_required()
def create_rule():
    if not can_manage():
        return jsonify({"error": "Owner or manager required"}), 403
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or type(body.get("camera_id")) is not int:
        return jsonify({"error": "Valid camera ID required"}), 400
    camera = Camera.query.filter_by(id=body.get("camera_id"), organization_id=org_id()).first()
    if camera is None:
        return jsonify({"error": "Camera not found"}), 404
    metric = body.get("metric")
    threshold = body.get("threshold")
    requirement = body.get("requirement")
    cooldown = body.get("cooldown_seconds", 120)
    if not isinstance(metric, str) or metric not in METRICS or not valid_number(threshold, METRICS[metric]["min"], METRICS[metric]["max"]):
        return jsonify({"error": "Choose a supported metric and valid threshold"}), 400
    if not isinstance(requirement, str) or not requirement.strip() or len(requirement) > 300 or type(cooldown) is not int or not 30 <= cooldown <= 86400:
        return jsonify({"error": "Requirement (1–300 characters) and cooldown (30–86400 seconds) required"}), 400
    zone_types = [z.type for z in Zone.query.filter_by(organization_id=org_id(), camera_id=camera.id).all()]
    if any(zone_types.count(kind) != 1 for kind in ("queue", "service", "exit")) or (metric == "uncovered_queue" and "counter" not in zone_types):
        return jsonify({"error": "Configure exactly one queue, service and exit zone, plus a counter zone for coverage rules"}), 400
    row = OperationalRule(organization_id=org_id(), camera_id=camera.id, requirement=requirement.strip(), metric=metric,
                          threshold=threshold, cooldown_seconds=cooldown)
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@operational_bp.delete("/rules/<int:rule_id>")
@jwt_required()
def delete_rule(rule_id):
    if not can_manage():
        return jsonify({"error": "Owner or manager required"}), 403
    row = OperationalRule.query.filter_by(id=rule_id, organization_id=org_id()).first_or_404()
    db.session.delete(row)
    db.session.commit()
    return jsonify({"ok": True})


@operational_bp.get("/summary")
@jwt_required()
def summary():
    camera_id = id_arg("camera_id")
    if not camera_id:
        return jsonify({"error": "Select a camera"}), 400
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id()).first_or_404()
    now = utcnow()
    query = Event.query.filter(Event.organization_id == org_id(), Event.camera_id == cam.id, Event.occurred_at >= now - timedelta(hours=24))
    events = [e for e in query.filter(Event.type.in_(FLOW_TYPES)).order_by(Event.occurred_at.desc()).all() if live_flow(e)]
    observations = [e for e in events if e.type == "service_observation"]
    journeys = [e for e in events if e.type == "service_journey"]
    last = observations[0] if observations else None
    fresh = last and now - last.occurred_at <= timedelta(seconds=60) and cam.status == "online"
    completed = [e for e in journeys if e.meta_json.get("outcome") == "service_zone_then_exit"]
    missed = [e for e in journeys if e.meta_json.get("outcome") == "exit_before_service_zone"]
    unresolved = [e for e in journeys if e.meta_json.get("outcome") == "unresolved"]
    waits = [e.meta_json["queue_wait_seconds"] for e in completed if e.meta_json.get("queue_wait_seconds") is not None]
    resolved = len(completed) + len(missed)
    alerts = query.filter(Event.type == "ops_watch_alert").order_by(Event.occurred_at.desc()).limit(25).all()
    zones = Zone.query.filter_by(organization_id=org_id(), camera_id=cam.id).all()
    from backend.app.models import DeliveredOrder
    order_query = DeliveredOrder.query.filter_by(organization_id=org_id(), site_id=cam.site_id)
    last_import = order_query.order_by(DeliveredOrder.imported_at.desc()).first()
    orders = order_query.filter(DeliveredOrder.delivered_at >= now-timedelta(hours=24)).all()
    durations = [(r.delivered_at-r.accepted_at).total_seconds() for r in orders]
    return jsonify({"camera_id": cam.id, "camera_status": cam.status, "zone_types": [z.type for z in zones],
        "status": "receiving_observations" if fresh else ("stale" if last else "no_observations"),
        "last_observation_at": last.occurred_at.isoformat()+"Z" if last else None,
        "latest": last.meta_json if fresh else None, "observation_samples": len(observations),
        "service_zone_journeys": len(completed) if events else None,
        "potential_missed_journeys": len(missed) if events else None,
        "unresolved_journeys": len(unresolved) if events else None,
        "potential_missed_service_pct": round(100*len(missed)/resolved, 1) if resolved else None,
        "average_wait_seconds": round(sum(waits)/len(waits), 1) if waits else None,
        "orders_delivered": len(orders) if last_import else None,
        "order_delivery_seconds": round(sum(durations)/len(durations),1) if durations else None,
        "order_source": "owner_uploaded_pos_kds_csv" if last_import else None,
        "pos_last_import_at": last_import.imported_at.isoformat()+"Z" if last_import else None,
        "site_id": cam.site_id, "customer_churn_rate": None,
        "alerts": [e.to_dict() for e in alerts], "window_hours": 24})


@operational_bp.post("/orders/import")
@jwt_required()
def import_delivered_orders():
    """Import actual completed order timestamps. No camera-to-order identity assumed."""
    import csv
    import io
    from datetime import datetime, timezone
    from backend.app.models import DeliveredOrder, Site
    if not can_manage():
        return jsonify({"error": "Owner or manager required"}), 403
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or type(body.get("site_id")) is not int:
        return jsonify({"error": "Valid site ID required"}), 400
    site = Site.query.filter_by(id=body["site_id"], organization_id=org_id()).first_or_404()
    content = body.get("csv_text")
    if not isinstance(content,str) or len(content) > 512_000:
        return jsonify({"error": "CSV text up to 512 KB required"}), 400
    def timestamp(value):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("timestamps require a timezone")
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    try:
        reader=csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
        if not {"order_id","accepted_at","delivered_at"}.issubset(reader.fieldnames or []):
            raise ValueError("Expected order_id,accepted_at,delivered_at")
        records={}
        now=utcnow()
        for row in reader:
            order_id=row["order_id"].strip()
            accepted, delivered=timestamp(row["accepted_at"]),timestamp(row["delivered_at"])
            if not order_id or len(order_id)>100 or not accepted<=delivered<=now+timedelta(seconds=10):
                raise ValueError("Invalid order identifier or timestamp sequence")
            if order_id in records and records[order_id]!=(accepted,delivered):
                raise ValueError("Conflicting duplicate order IDs")
            records[order_id]=(accepted,delivered)
        if not records or len(records)>5000:
            raise ValueError("CSV requires 1–5000 orders")
    except (ValueError,TypeError,AttributeError,csv.Error) as e:
        return jsonify({"error":f"Invalid order CSV: {e}"}),400
    for key,(accepted,delivered) in records.items():
        record=DeliveredOrder.query.filter_by(organization_id=org_id(),site_id=site.id,order_id=key).first()
        if record is None:
            record=DeliveredOrder(organization_id=org_id(),site_id=site.id,order_id=key)
            db.session.add(record)
        record.accepted_at=accepted; record.delivered_at=delivered; record.imported_at=now
    db.session.commit()
    return jsonify({"imported_orders":len(records),"source":"owner_uploaded_pos_kds_csv","site_id":site.id}),201


@operational_bp.route("/rules/propose", methods=["POST"])
@jwt_required()
def propose_rule():
    if not can_manage():
        return jsonify({"error": "Owner or manager required"}), 403
    body = request.get_json(silent=True) or {}
    requirement = body.get("requirement") if isinstance(body, dict) else ""
    if not isinstance(requirement, str):
        return jsonify({"error": "Requirement text required"}), 400
    proposal = propose_rule_from_text(requirement)
    if not proposal.get("supported"):
        proposal["error"] = proposal.get("reason", "Unsupported requirement")
        return jsonify(proposal), 422
    return jsonify(proposal), 200


@operational_bp.route("/correlation", methods=["GET"])
@jwt_required()
def order_counter_correlation():
    from backend.app.models import DeliveredOrder
    raw_cam = request.args.get("camera_id")
    try:
        camera_id = parse_id(raw_cam)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid camera_id required"}), 400
    camera = Camera.query.filter_by(id=camera_id, organization_id=org_id()).first_or_404()
    try:
        hours = int_arg("hours", 24, 1, 168)
        tolerance = max(10, min(600, int(request.args.get("tolerance_seconds", 60))))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid hours or tolerance_seconds"}), 400

    since = utcnow() - timedelta(hours=hours)
    orders = (
        DeliveredOrder.query.filter(
            DeliveredOrder.organization_id == org_id(),
            DeliveredOrder.site_id == camera.site_id,
            DeliveredOrder.delivered_at >= since,
        )
        .order_by(DeliveredOrder.delivered_at.desc())
        .limit(500)
        .all()
    )
    observations = (
        Event.query.filter(
            Event.organization_id == org_id(),
            Event.camera_id == camera.id,
            Event.type == "service_observation",
            Event.occurred_at >= since,
        )
        .order_by(Event.occurred_at.desc())
        .limit(2000)
        .all()
    )
    result = correlate_orders_with_observations(orders, observations, tolerance_seconds=tolerance)
    result.update({"camera_id": camera.id, "site_id": camera.site_id, "window_hours": hours})
    return jsonify(result)


@operational_bp.route("/rules/tuning", methods=["GET"])
@jwt_required()
def rule_tuning_suggestions():
    """Return real feedback counts and tuning suggestions for operational rules on a camera."""
    raw_cam = request.args.get("camera_id")
    query = OperationalRule.query.filter_by(organization_id=org_id())
    if raw_cam is not None and raw_cam != "":
        try:
            camera_id = parse_id(raw_cam)
        except (TypeError, ValueError):
            return jsonify({"error": "Valid camera_id required"}), 400
        Camera.query.filter_by(id=camera_id, organization_id=org_id()).first_or_404()
        query = query.filter_by(camera_id=camera_id)

    rules = query.order_by(OperationalRule.id.desc()).all()
    if not rules:
        return jsonify({"suggestions": []})

    since = utcnow() - timedelta(days=30)
    alerts = (
        Event.query.filter(
            Event.organization_id == org_id(),
            Event.type == "ops_watch_alert",
            Event.occurred_at >= since,
        )
        .order_by(Event.occurred_at.desc())
        .limit(2000)
        .all()
    )
    by_rule: dict[int, list] = {}
    for ev in alerts:
        rid = (ev.meta_json or {}).get("rule_id")
        if rid is not None:
            by_rule.setdefault(int(rid), []).append(ev)

    return jsonify({"suggestions": [suggest_rule_tuning(r, by_rule.get(r.id, [])) for r in rules]})


@operational_bp.route("/sample-run", methods=["POST"])
@jwt_required()
def run_sample_video():
    """Run real ONNX + ByteTrack + ServiceFlowAnalyzer on samples/test.mp4 for a camera."""
    import sys
    import uuid
    from pathlib import Path
    import cv2

    if not can_manage():
        return jsonify({"error": "Owner or manager required"}), 403
    body = request.get_json(silent=True) or {}
    try:
        camera_id = int(body.get("camera_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid camera_id required"}), 400

    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id()).first_or_404()
    root = Path(__file__).resolve().parents[2]
    sample_path = root / "samples" / "test.mp4"
    nano_path = root / "edge-agent" / "models" / "yolox_nano.onnx"
    small_path = root / "edge-agent" / "models" / "yolox_s.onnx"
    prefer_small = str(body.get("model") or "").lower() == "small"
    model_path = small_path if (prefer_small and small_path.exists()) else (nano_path if nano_path.exists() else small_path)
    if not sample_path.exists() or not model_path.exists():
        return jsonify({"error": "samples/test.mp4 or edge-agent ONNX model not found"}), 404

    zones = Zone.query.filter_by(organization_id=org_id(), camera_id=cam.id).all()
    zone_types = [z.type for z in zones]
    if body.get("auto_setup_zones") and any(zone_types.count(k) != 1 for k in ("queue", "service", "exit")):
        for z in zones:
            if z.type in ("queue", "service", "exit", "counter"):
                db.session.delete(z)
        db.session.flush()
        defaults = [
            ("queue", "Sample Queue Zone", [{"x": 0.0, "y": 0.0}, {"x": 0.35, "y": 0.0}, {"x": 0.35, "y": 1.0}, {"x": 0.0, "y": 1.0}]),
            ("service", "Sample Service Zone", [{"x": 0.35, "y": 0.0}, {"x": 0.65, "y": 0.0}, {"x": 0.65, "y": 1.0}, {"x": 0.35, "y": 1.0}]),
            ("exit", "Sample Exit Zone", [{"x": 0.65, "y": 0.0}, {"x": 0.85, "y": 0.0}, {"x": 0.85, "y": 1.0}, {"x": 0.65, "y": 1.0}]),
            ("counter", "Sample Counter Zone", [{"x": 0.85, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, {"x": 0.85, "y": 1.0}]),
        ]
        for ztype, zname, poly in defaults:
            db.session.add(Zone(organization_id=org_id(), camera_id=cam.id, type=ztype, name=zname, polygon_json=poly))
        db.session.flush()
        zones = Zone.query.filter_by(organization_id=org_id(), camera_id=cam.id).all()

    edge_dir = str(root / "edge-agent")
    if edge_dir not in sys.path:
        sys.path.insert(0, edge_dir)
    from detector import OnnxDetector
    from tracker import ByteTracker
    from service_flow import ServiceFlowAnalyzer

    detector = OnnxDetector(str(model_path), conf_threshold=0.35)
    tracker = ByteTracker()
    analyzer = ServiceFlowAnalyzer()
    analyzer.sample_interval = 0.0  # emit observation for decoded sample frames

    zone_dicts = [z.to_dict() for z in zones]
    cap = cv2.VideoCapture(str(sample_path))
    frames_processed = 0
    detections_total = 0
    track_ids_seen = set()
    emitted_events = []
    now_ts = utcnow()

    try:
        while frames_processed < 25:
            ok, frame = cap.read()
            if not ok:
                break
            dets = detector.detect(frame)
            tracks = tracker.update(dets)
            detections_total += len(dets)
            for t in tracks:
                track_ids_seen.add(t["track_id"])
            out = analyzer.analyze(frame, dets, tracks, zone_dicts, {"now": float(frames_processed) * 0.5})
            for ev in out:
                emitted_events.append((frames_processed, ev))
            frames_processed += 1
    finally:
        cap.release()

    observations_recorded = 0
    journeys_recorded = 0
    alerts_created = 0
    latest_observation = None
    for idx, ev in emitted_events:
        meta = dict(ev.get("meta") or {})
        meta["source"] = "edge_onnx"
        meta["schema"] = "service_flow_v1"
        meta["sample_video"] = "samples/test.mp4"
        evt = Event(
            organization_id=org_id(),
            camera_id=cam.id,
            type=ev["event_type"],
            severity=ev.get("severity") or "low",
            source_uid=f"sample-{cam.id}-{uuid.uuid4().hex}",
            occurred_at=now_ts - timedelta(seconds=max(0, 25 - idx)),
            meta_json=meta,
        )
        db.session.add(evt)
        db.session.flush()
        if evt.type == "service_observation":
            observations_recorded += 1
            latest_observation = meta
            alerts_created += len(evaluate_rules(evt))
        elif evt.type == "service_journey":
            journeys_recorded += 1

    set_camera_status(cam, "online", at=now_ts, source="flow")
    cam.last_seen_at = now_ts
    db.session.commit()

    return jsonify(
        {
            "ok": True,
            "camera_id": cam.id,
            "video": "samples/test.mp4",
            "model": model_path.name,
            "frames_processed": frames_processed,
            "detections_total": detections_total,
            "tracks_total": len(track_ids_seen),
            "observations_recorded": observations_recorded,
            "journeys_recorded": journeys_recorded,
            "alerts_created": alerts_created,
            "latest_observation": latest_observation,
        }
    )


@operational_bp.get("/metrics")
@jwt_required()
def core_detection_metrics():
    """Aggregate real Phase 2 core detection & tracking metrics from stored events (no synthetic data)."""
    raw_cam = request.args.get("camera_id")
    try:
        camera_id = parse_id(raw_cam)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid camera_id required"}), 400
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id()).first_or_404()
    try:
        hours = int_arg("hours", 24, 1, 168)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid hours"}), 400

    since = utcnow() - timedelta(hours=hours)
    core_types = ("line_cross", "intrusion", "after_hours", "loitering", "counter_unstaffed", "vehicle_gate")
    events = (
        Event.query.filter(
            Event.organization_id == org_id(),
            Event.camera_id == cam.id,
            Event.type.in_(core_types),
            Event.occurred_at >= since,
        )
        .order_by(Event.occurred_at.desc())
        .limit(2000)
        .all()
    )

    in_count = 0
    out_count = 0
    counts_by_type = {t: 0 for t in core_types}
    hourly: dict[int, int] = {}

    for ev in events:
        counts_by_type[ev.type] = counts_by_type.get(ev.type, 0) + 1
        meta = ev.meta_json or {}
        if ev.type == "line_cross":
            direction = str(meta.get("direction") or "").lower()
            if direction == "in":
                in_count += 1
            elif direction == "out":
                out_count += 1
            h = ev.occurred_at.hour
            hourly[h] = hourly.get(h, 0) + 1

    hourly_traffic = [{"hour": h, "count": hourly[h]} for h in sorted(hourly)]
    peak_entry = max(hourly_traffic, key=lambda x: x["count"]) if hourly_traffic else None

    return jsonify(
        {
            "camera_id": cam.id,
            "window_hours": hours,
            "in_count": in_count,
            "out_count": out_count,
            "net_occupancy": max(0, in_count - out_count),
            "peak_hour": peak_entry["hour"] if peak_entry else None,
            "peak_hour_count": peak_entry["count"] if peak_entry else 0,
            "hourly_traffic": hourly_traffic,
            "counts_by_type": counts_by_type,
            "total_core_events": len(events),
            "recent_events": [e.to_dict() for e in events[:10]],
        }
    )




