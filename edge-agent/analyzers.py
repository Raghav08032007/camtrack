"""Modular Edge-Agent Analyzer Plugin Interface (Step 2).

Each analyzer receives (frame, detections, tracks, zones, ctx) and emits
structured events with confidence, severity, cooldown_key, and metadata.
Core 7 analyzers rely strictly on person/vehicle detections, tracks, zones,
and frame health. Experimental hazard analyzers are off by default unless
explicitly enabled per site.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

import cv2
import numpy as np

from edge_core.plate_reader import read_crop
from service_flow import ServiceFlowAnalyzer
from zones import crossed_line, is_within_schedule, point_in_polygon

PERSON_LABELS = {"person"}
VEHICLE_LABELS = {"car", "truck", "bus", "motorcycle", "bicycle"}


class BaseAnalyzer(ABC):
    name: str = "base"
    experimental: bool = False

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    @abstractmethod
    def analyze(
        self,
        frame: np.ndarray | None,
        detections: list[dict[str, Any]],
        tracks: list[dict[str, Any]],
        zones: list[dict[str, Any]],
        ctx: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Return list of structured event dicts."""


class ZoneIntrusionAnalyzer(BaseAnalyzer):
    """1. Zone intrusion & after-hours entry using person/vehicle tracks and polygon zones."""

    name = "zone_intrusion"

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        # the frame's own time, so a recorded clip replays with the hours it was recorded in
        local_now = datetime.fromtimestamp(float(ctx.get("now", time.time())))
        for zone in zones:
            ztype = zone.get("type", "intrusion")
            if ztype not in ("intrusion", "after_hours"):
                continue
            if not is_within_schedule(zone.get("schedule_json") or {}, now=local_now):
                continue
            poly = zone.get("polygon_json") or []
            hits = [
                t for t in tracks
                if t.get("label") in PERSON_LABELS | VEHICLE_LABELS
                and point_in_polygon(t["centroid"][0], t["centroid"][1], poly)
            ]
            if hits:
                conf = round(max(float(h.get("confidence", 0.7)) for h in hits), 2)
                events.append({
                    "event_type": ztype,
                    "label": hits[0]["label"],
                    "confidence": conf,
                    "severity": "high",
                    "zone_id": zone.get("id"),
                    "cooldown_key": f"intrusion:{zone.get('id')}",
                    "meta": {"zone_name": zone.get("name"), "count": len(hits), "track_ids": [h["track_id"] for h in hits]},
                })
        return events


class InOutCountingAnalyzer(BaseAnalyzer):
    """2. Tripwire line crossing in/out counting & hourly peak tracking."""

    name = "in_out_counting"

    def __init__(self, config=None):
        super().__init__(config)
        self.counts_by_zone: dict[Any, dict[str, int]] = {}
        self.hourly_peaks: dict[int, int] = {}

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        hour = int(time.localtime(ctx.get("now", time.time())).tm_hour)
        for zone in zones:
            if zone.get("type") != "line":
                continue
            poly = zone.get("polygon_json") or []
            zid = zone.get("id")
            bucket = self.counts_by_zone.setdefault(zid, {"in": 0, "out": 0})
            for t in tracks:
                if t.get("label") not in PERSON_LABELS | VEHICLE_LABELS:
                    continue
                prev_c = t.get("prev_centroid", t["centroid"])
                cur_c = t["centroid"]
                if crossed_line(prev_c, cur_c, poly):
                    a, b = poly[:2]
                    side = (b["x"] - a["x"]) * (cur_c[1] - a["y"]) - (b["y"] - a["y"]) * (cur_c[0] - a["x"])
                    direction = "in" if side <= 0 else "out"
                    bucket[direction] += 1
                    self.hourly_peaks[hour] = self.hourly_peaks.get(hour, 0) + 1
                    events.append({
                        "event_type": "line_cross",
                        "label": f"{t['label']}_{direction}",
                        "confidence": round(float(t.get("confidence", 0.75)), 2),
                        "severity": "low",
                        "zone_id": zid,
                        "cooldown_key": f"line:{zid}:{t['track_id']}",
                        "meta": {"direction": direction, "totals": dict(bucket), "hour": hour, "hourly_count": self.hourly_peaks[hour]},
                    })
        return events


class QueueWaitAnalyzer(BaseAnalyzer):
    """3. Queue length, wait time, and walk-away detection."""

    name = "queue_wait"

    def __init__(self, config=None):
        super().__init__(config)
        self.enter_ts: dict[tuple[Any, int], float] = {}
        self.active_in_queue: dict[Any, set[int]] = {}

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        now = float(ctx.get("now", time.time()))
        max_len = int(self.config.get("max_queue_length", 5))
        max_wait = float(self.config.get("max_wait_seconds", 120.0))
        min_walkaway_wait = float(self.config.get("walkaway_min_seconds", 15.0))

        for zone in zones:
            if zone.get("type") != "queue" or any(z.get("type") == "service" for z in zones):
                continue
            zid = zone.get("id")
            poly = zone.get("polygon_json") or []
            cur_ids: set[int] = set()
            long_waiters: list[int] = []
            for t in tracks:
                if t.get("label") not in PERSON_LABELS:
                    continue
                if point_in_polygon(t["centroid"][0], t["centroid"][1], poly):
                    tid = int(t["track_id"])
                    cur_ids.add(tid)
                    self.enter_ts.setdefault((zid, tid), now)
                    if now - self.enter_ts[(zid, tid)] >= max_wait:
                        long_waiters.append(tid)

            prev_ids = self.active_in_queue.get(zid, set())
            left_ids = prev_ids - cur_ids
            walkaways = [tid for tid in left_ids if now - self.enter_ts.get((zid, tid), now) >= min_walkaway_wait]
            for tid in left_ids:
                self.enter_ts.pop((zid, tid), None)
            self.active_in_queue[zid] = cur_ids

            if len(cur_ids) >= max_len or long_waiters:
                events.append({
                    "event_type": "queue_surge",
                    "label": "queue_long",
                    "confidence": 0.85,
                    "severity": "medium",
                    "zone_id": zid,
                    "cooldown_key": f"queue:{zid}",
                    "meta": {"queue_length": len(cur_ids), "long_wait_tracks": long_waiters},
                })
            if walkaways:
                events.append({
                    "event_type": "queue_walkaway",
                    "label": "walkaway",
                    "confidence": 0.78,
                    "severity": "medium",
                    "zone_id": zid,
                    "cooldown_key": f"walkaway:{zid}",
                    "meta": {"walkaway_tracks": walkaways, "count": len(walkaways)},
                })
        return events


class CounterStaffedAnalyzer(BaseAnalyzer):
    """4. Counter staffed vs. unstaffed duration."""

    name = "counter_staffed"

    def __init__(self, config=None):
        super().__init__(config)
        self.unstaffed_since: dict[Any, float | None] = {}

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        now = float(ctx.get("now", time.time()))
        threshold = float(self.config.get("unstaffed_alert_seconds", 60.0))

        for zone in zones:
            if zone.get("type") != "counter":
                continue
            zid = zone.get("id")
            poly = zone.get("polygon_json") or []
            staff = [
                t for t in tracks
                if t.get("label") in PERSON_LABELS
                and point_in_polygon(t["centroid"][0], t["centroid"][1], poly)
            ]
            if staff:
                self.unstaffed_since[zid] = None
            else:
                if self.unstaffed_since.get(zid) is None:
                    self.unstaffed_since[zid] = now
                elapsed = now - self.unstaffed_since[zid]
                if elapsed >= threshold:
                    events.append({
                        "event_type": "counter_unstaffed",
                        "label": "unstaffed",
                        "confidence": 0.85,
                        "severity": "medium",
                        "zone_id": zid,
                        "cooldown_key": f"unstaffed:{zid}",
                        "meta": {"unstaffed_seconds": round(elapsed, 1), "zone_name": zone.get("name")},
                    })
        return events


class DwellLoiteringAnalyzer(BaseAnalyzer):
    """5. Dwell / loitering detection inside flagged zones."""

    name = "dwell_loitering"

    def __init__(self, config=None):
        super().__init__(config)
        self.first_seen: dict[tuple[Any, int], float] = {}

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        now = float(ctx.get("now", time.time()))
        dwell_limit = float(self.config.get("loiter_seconds", 90.0))

        for zone in zones:
            if zone.get("type") not in ("dwell", "loiter", "count"):
                continue
            zid = zone.get("id")
            poly = zone.get("polygon_json") or []
            cur_ids: set[int] = set()
            for t in tracks:
                if t.get("label") not in PERSON_LABELS:
                    continue
                if point_in_polygon(t["centroid"][0], t["centroid"][1], poly):
                    tid = int(t["track_id"])
                    cur_ids.add(tid)
                    self.first_seen.setdefault((zid, tid), now)
                    dwell = now - self.first_seen[(zid, tid)]
                    if dwell >= dwell_limit:
                        events.append({
                            "event_type": "loitering",
                            "label": "person_dwell",
                            "confidence": round(float(t.get("confidence", 0.8)), 2),
                            "severity": "medium",
                            "zone_id": zid,
                            "cooldown_key": f"loiter:{zid}:{tid}",
                            "meta": {"track_id": tid, "dwell_seconds": round(dwell, 1)},
                        })
            stale = [k for k in self.first_seen if k[0] == zid and k[1] not in cur_ids]
            for k in stale:
                del self.first_seen[k]
        return events


class CameraHealthAnalyzer(BaseAnalyzer):
    """6. Camera health checks: dark/blocked, blurred, or camera moved/shaken."""

    name = "camera_health"

    def __init__(self, config=None):
        super().__init__(config)
        self.prev_gray: np.ndarray | None = None

    def analyze(self, frame, detections, tracks, zones, ctx):
        if frame is None or frame.size == 0:
            return []
        events = []
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_luma = float(np.mean(gray))
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        dark_thresh = float(self.config.get("dark_mean_threshold", 25.0))
        blur_thresh = float(self.config.get("blur_laplacian_threshold", 35.0))
        move_thresh = float(self.config.get("moved_diff_threshold", 35.0))

        if mean_luma < dark_thresh:
            events.append({
                "event_type": "camera_dark_blocked",
                "label": "dark_or_blocked",
                "confidence": 0.92,
                "severity": "high",
                "zone_id": None,
                "cooldown_key": "health:dark",
                "meta": {"mean_luma": round(mean_luma, 2)},
            })
        elif lap_var < blur_thresh:
            events.append({
                "event_type": "camera_blurred",
                "label": "blurred",
                "confidence": 0.85,
                "severity": "medium",
                "zone_id": None,
                "cooldown_key": "health:blur",
                "meta": {"laplacian_var": round(lap_var, 2)},
            })

        small = cv2.resize(gray, (64, 36))
        if self.prev_gray is not None:
            diff = float(np.mean(cv2.absdiff(self.prev_gray, small)))
            if diff > move_thresh and mean_luma >= dark_thresh:
                events.append({
                    "event_type": "camera_moved",
                    "label": "camera_shifted",
                    "confidence": 0.8,
                    "severity": "medium",
                    "zone_id": None,
                    "cooldown_key": "health:moved",
                    "meta": {"frame_diff": round(diff, 2)},
                })
        self.prev_gray = small
        return events


class VehicleGateAnalyzer(BaseAnalyzer):
    """7. Vehicle in/out & dwell at gate zones (plate OCR only if explicitly validated)."""

    name = "vehicle_gate"

    def __init__(self, config=None):
        super().__init__(config)
        self.vehicle_enter: dict[tuple[Any, int], float] = {}

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        now = float(ctx.get("now", time.time()))
        dwell_thresh = float(self.config.get("gate_dwell_seconds", 120.0))

        for zone in zones:
            if zone.get("type") != "gate":
                continue
            zid = zone.get("id")
            poly = zone.get("polygon_json") or []
            cur_ids: set[int] = set()
            for t in tracks:
                if t.get("label") not in VEHICLE_LABELS:
                    continue
                if point_in_polygon(t["centroid"][0], t["centroid"][1], poly):
                    tid = int(t["track_id"])
                    cur_ids.add(tid)
                    is_new = (zid, tid) not in self.vehicle_enter
                    self.vehicle_enter.setdefault((zid, tid), now)
                    dwell = now - self.vehicle_enter[(zid, tid)]
                    if is_new:
                        meta = {"track_id": tid}
                        # Only when the shop turned plate reading on and a validated reader is installed.
                        plate = read_crop(ctx.get("plate_reader"), frame, t.get("bbox"))
                        if plate:
                            meta.update(plate)
                        events.append({
                            "event_type": "vehicle_gate_entry",
                            "label": t["label"],
                            "confidence": round(float(t.get("confidence", 0.8)), 2),
                            "severity": "low",
                            "zone_id": zid,
                            "cooldown_key": f"gate_entry:{zid}:{tid}",
                            "meta": meta,
                        })
                    elif dwell >= dwell_thresh:
                        events.append({
                            "event_type": "vehicle_gate_dwell",
                            "label": t["label"],
                            "confidence": round(float(t.get("confidence", 0.8)), 2),
                            "severity": "medium",
                            "zone_id": zid,
                            "cooldown_key": f"gate_dwell:{zid}:{tid}",
                            "meta": {"track_id": tid, "dwell_seconds": round(dwell, 1)},
                        })
            stale = [k for k in self.vehicle_enter if k[0] == zid and k[1] not in cur_ids]
            for k in stale:
                del self.vehicle_enter[k]
        return events


# ── Experimental Hazard Analyzers (off unless explicitly enabled per site) ────

class ExperimentalFireSmokeAnalyzer(BaseAnalyzer):
    """Experimental: HSV orange/flame pixel ratio heuristic. Lim: false alarms on sunsets/orange lights."""

    name = "fire_smoke"
    experimental = True

    def analyze(self, frame, detections, tracks, zones, ctx):
        if frame is None or frame.size == 0:
            return []
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        flame_mask = (hsv[:, :, 0] <= 25) & (hsv[:, :, 1] >= 160) & (hsv[:, :, 2] >= 180)
        ratio = float(np.mean(flame_mask))
        thresh = float(self.config.get("fire_pixel_ratio", 0.03))
        if ratio >= thresh:
            return [{
                "event_type": "fire_smoke_experimental",
                "label": "fire_candidate",
                "confidence": round(min(0.95, 0.5 + ratio * 4), 2),
                "severity": "high",
                "zone_id": None,
                "cooldown_key": "exp:fire_smoke",
                "meta": {"flame_pixel_ratio": round(ratio, 4), "experimental": True},
            }]
        return []


class ExperimentalFallAssistiveAnalyzer(BaseAnalyzer):
    """Experimental assistive-only fall check from person bbox aspect ratio (width > height * 1.25)."""

    name = "fall_assistive"
    experimental = True

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        ratio_thresh = float(self.config.get("aspect_ratio_threshold", 1.25))
        for t in tracks:
            if t.get("label") not in PERSON_LABELS:
                continue
            x1, y1, x2, y2 = t.get("bbox", [0, 0, 0, 0])
            bw = max(1e-4, x2 - x1)
            bh = max(1e-4, y2 - y1)
            if bw / bh >= ratio_thresh:
                events.append({
                    "event_type": "fall_assistive_experimental",
                    "label": "horizontal_posture",
                    "confidence": round(float(t.get("confidence", 0.7)), 2),
                    "severity": "high",
                    "zone_id": None,
                    "cooldown_key": f"exp:fall:{t['track_id']}",
                    "meta": {"aspect_ratio": round(bw / bh, 2), "assistive_only": True, "experimental": True},
                })
        return events


class ExperimentalSpillAnalyzer(BaseAnalyzer):
    """Experimental: floor-region high-saturation patch heuristic. Lim: colored mats/sunbeams trigger."""

    name = "spill"
    experimental = True

    def analyze(self, frame, detections, tracks, zones, ctx):
        if frame is None or frame.size == 0:
            return []
        h = frame.shape[0]
        floor_roi = frame[int(h * 0.6):, :]
        if floor_roi.size == 0:
            return []
        hsv = cv2.cvtColor(floor_roi, cv2.COLOR_BGR2HSV)
        sat_ratio = float(np.mean(hsv[:, :, 1] > 165))
        thresh = float(self.config.get("spill_sat_ratio", 0.25))
        if sat_ratio >= thresh:
            return [{
                "event_type": "spill_experimental",
                "label": "floor_spill_candidate",
                "confidence": round(min(0.9, 0.5 + sat_ratio), 2),
                "severity": "medium",
                "zone_id": None,
                "cooldown_key": "exp:spill",
                "meta": {"sat_ratio": round(sat_ratio, 3), "experimental": True},
            }]
        return []


class ExperimentalPPEAnalyzer(BaseAnalyzer):
    """Experimental: emits PPE alerts ONLY when a PPE-trained model emits hardhat_off/vest_off."""

    name = "ppe"
    experimental = True

    def analyze(self, frame, detections, tracks, zones, ctx):
        events = []
        for d in detections:
            lbl = str(d.get("label", "")).lower()
            if lbl in ("hardhat_off", "vest_off", "no_hardhat", "no_vest"):
                events.append({
                    "event_type": "ppe_violation_experimental",
                    "label": lbl,
                    "confidence": round(float(d.get("confidence", 0.7)), 2),
                    "severity": "high",
                    "zone_id": None,
                    "cooldown_key": f"exp:ppe:{lbl}",
                    "meta": {"experimental": True},
                })
        return events


class AnalyzerPipeline:
    """Runs core + opted-in experimental analyzers with per-site thresholds and cooldowns."""

    def __init__(
        self,
        site_config: dict[str, Any] | None = None,
        enable_experimental: list[str] | None = None,
        cooldown_seconds: float = 30.0,
    ) -> None:
        cfg = site_config or {}
        exp_set = set(enable_experimental or [])
        self.cooldown_seconds = cooldown_seconds
        self._last_fired: dict[str, float] = {}
        self.plate_reader = None  # set by the agent only when plate reading is on and a reader is installed

        self.analyzers: list[BaseAnalyzer] = [
            ZoneIntrusionAnalyzer(cfg.get("zone_intrusion")),
            InOutCountingAnalyzer(cfg.get("in_out_counting")),
            QueueWaitAnalyzer(cfg.get("queue_wait")),
            CounterStaffedAnalyzer(cfg.get("counter_staffed")),
            DwellLoiteringAnalyzer(cfg.get("dwell_loitering")),
            CameraHealthAnalyzer(cfg.get("camera_health")),
            VehicleGateAnalyzer(cfg.get("vehicle_gate")),
            ServiceFlowAnalyzer(),
        ]
        exp_map = {
            "fire_smoke": ExperimentalFireSmokeAnalyzer(cfg.get("fire_smoke")),
            "fall_assistive": ExperimentalFallAssistiveAnalyzer(cfg.get("fall_assistive")),
            "spill": ExperimentalSpillAnalyzer(cfg.get("spill")),
            "ppe": ExperimentalPPEAnalyzer(cfg.get("ppe")),
        }
        for key in exp_set:
            if key in exp_map:
                self.analyzers.append(exp_map[key])

    def run(
        self,
        frame: np.ndarray | None,
        detections: list[dict[str, Any]],
        tracks: list[dict[str, Any]],
        zones: list[dict[str, Any]],
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        ts = float(now if now is not None else time.time())
        ctx = {"now": ts, "plate_reader": self.plate_reader}
        emitted: list[dict[str, Any]] = []
        health_invalid = False
        for analyzer in self.analyzers:
            if analyzer.name == "service_flow" and health_invalid:
                continue
            candidates = analyzer.analyze(frame, detections, tracks, zones, ctx)
            if analyzer.name == "camera_health":
                health_invalid = any(e["event_type"] in {"camera_dark_blocked", "camera_blurred", "camera_moved"} for e in candidates)
            for ev in candidates:
                ck = ev.get("cooldown_key") or ev["event_type"]
                last = self._last_fired.get(ck)
                if last is not None and ts - last < self.cooldown_seconds:
                    continue
                self._last_fired[ck] = ts
                emitted.append(ev)
        return emitted
