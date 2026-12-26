"""Anonymous, camera-local service flow observations. No identity or order inference."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import uuid


@dataclass
class Visit:
    joined: float
    last_seen: float
    service_at: float | None = None


class ServiceFlowAnalyzer:
    """Tracks queue -> customer-side service -> exit in one uninterrupted view.

    A disappearing track is unresolved, never counted as a walkout. A service-zone
    transition is a proxy for service, not a verified transaction or delivery.
    """
    name = "service_flow"

    def __init__(self, config=None):
        self.visits = {}
        self.finished = {}
        self.last_sample = None
        self.sample_interval = 10.0
        self.lost_after = 5.0
        self.max_gap = 15.0
        self.last_frame = None

    def analyze(self, frame, detections, tracks, zones, ctx):
        from zones import point_in_polygon, is_within_schedule
        now = float(ctx["now"])
        local_now = datetime.fromtimestamp(now)
        by_type = {kind: [z for z in zones if z.get("type") == kind and is_within_schedule(z.get("schedule_json") or {}, now=local_now)]
                   for kind in ("queue", "service", "exit", "counter")}
        # Require one unambiguous layout per camera (multiple staff polygons allowed).
        if any(len(by_type[k]) != 1 for k in ("queue", "service", "exit")):
            self.visits.clear()
            return []
        queue, service, exit_zone = (by_type[k][0] for k in ("queue", "service", "exit"))
        def inside(t, z):
            return point_in_polygon(*t["centroid"], z.get("polygon_json") or [])
        people = [t for t in tracks if t.get("label") == "person"]
        current_ids = {t["track_id"] for t in people}
        events = []
        def emit(kind, meta):
            events.append({"event_type": kind, "label": kind, "severity": "low", "confidence": None,
                           "zone_id": queue["id"], "cooldown_key": uuid.uuid4().hex,
                           "meta": {**meta, "zone_id": queue["id"]}})
        def resolve(tid, outcome, now):
            visit = self.visits.pop(tid)
            self.finished[tid] = now
            emit("service_journey", {"outcome": outcome,
                 "queue_wait_seconds": round(visit.service_at - visit.joined, 1) if visit.service_at is not None else None,
                 "observed_duration_seconds": round(max(0, visit.last_seen - visit.joined), 1)})
        if self.last_frame is not None and now - self.last_frame > self.max_gap:
            for tid in list(self.visits):
                resolve(tid, "unresolved", now)
        self.last_frame = now
        for tid in list(self.finished):
            if now - self.finished[tid] > 60 and tid not in current_ids:
                del self.finished[tid]
        for t in people:
            tid = t["track_id"]
            if tid in self.finished:
                continue
            in_q, in_s, in_x = (inside(t, z) for z in (queue, service, exit_zone))
            if sum((in_q, in_s, in_x)) != 1:
                if tid in self.visits:
                    self.visits[tid].last_seen = now
                continue
            if in_q and tid not in self.visits:
                self.visits[tid] = Visit(now, now)
            visit = self.visits.get(tid)
            if visit is None:
                continue
            visit.last_seen = now
            if in_s and visit.service_at is None:
                visit.service_at = now
            if in_x:
                resolve(tid, "service_zone_then_exit" if visit.service_at is not None else "exit_before_service_zone", now)
        for tid, visit in list(self.visits.items()):
            if now - visit.last_seen > self.lost_after:
                resolve(tid, "unresolved", now)
        if self.last_sample is None or now - self.last_sample >= self.sample_interval:
            self.last_sample = now
            waiting = [t for t in people if inside(t, queue) and t["track_id"] in self.visits and self.visits[t["track_id"]].service_at is None]
            waits = [now - self.visits[t["track_id"]].joined for t in waiting]
            coverage = sum(any(inside(t, z) for z in by_type["counter"]) for t in people) if by_type["counter"] else None
            emit("service_observation", {"queue_depth": len(waiting), "longest_wait_seconds": round(max(waits, default=0), 1),
                                          "counter_zone_people": coverage})
        return events
