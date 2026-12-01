"""Owner Prompt Activity Tracker & Business Owner Reporting Engine (Phase 32).

Bridges custom business-owner prompts with live multi-frame video analysis
(PTA + VerticalInference + ByteTrack + WorkerEfficiency), persists every
matching activity note, and delivers structured multilingual Owner Reports
plus WhatsApp / Web Push notification payloads.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np

from edge_core.bytetrack import ByteTracker
from edge_core.pta_analyzer import (
    analyze_people_things_actions,
    build_owner_requirement_report,
)
from edge_core.worker_efficiency import WorkerEfficiencyEngine


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Keyword -> (activity_tag, severity, owner_action_hint)
PROMPT_TRIGGER_MAP: list[tuple[tuple[str, ...], str, str, str]] = [
    (("table", "wait", "unattended", "waiter"), "table_unattended", "high", "Dispatch a waiter immediately to the waiting table."),
    (("chef", "dish", "cook", "kitchen", "slow"), "chef_output_check", "medium", "Check kitchen station prep and chef dish throughput."),
    (("shoplift", "conceal", "theft", "steal", "bag"), "concealment_alert", "critical", "Review live aisle clip and alert store floor security."),
    (("cashier", "idle", "counter", "queue", "bill"), "counter_queue_alert", "high", "Open an extra billing counter or reassign idle cashier."),
    (("ppe", "hardhat", "helmet", "vest", "goggle", "mask", "glove"), "ppe_compliance_check", "critical", "Halt entry until worker puts on required PPE."),
    (("fire", "smoke", "flame", "spill", "leak"), "hazard_alert", "critical", "Trigger emergency protocol and inspect zone immediately."),
    (("forklift", "proximity", "pedestrian", "machine", "guard"), "industrial_safety_alert", "critical", "Warn operator and enforce safe pedestrian clearance."),
    (("fall", "collapsed", "patient", "crowd", "triage"), "medical_fall_alert", "critical", "Send medical/response staff to the exact camera zone."),
    (("tailgat", "unauthorized", "badge", "intrusion", "trespass"), "access_security_alert", "critical", "Lock zone door and dispatch security guard."),
    (("cattle", "calving", "animal", "elephant", "boar", "crop", "irrigat"), "farm_ops_alert", "high", "Alert farm supervisor and activate perimeter deterrent."),
    (("labor", "worker", "staff", "efficiency", "headcount", "present"), "workforce_efficiency_note", "medium", "Review labor headcount and shift efficiency breakdown."),
]

REPORT_HEADERS = {
    "en": "CamTrack Owner Activity Report",
    "ta": "CamTrack உரிமையாளர் செயல்பாட்டு அறிக்கை",
    "hi": "CamTrack मालिक गतिविधि रिपोर्ट",
}


class OwnerPromptTracker:
    """In-memory persistent tracker of owner watch prompts and noted activities."""

    _watches: dict[str, dict[str, Any]] = {}
    _notes: list[dict[str, Any]] = []

    @classmethod
    def clear(cls) -> None:
        cls._watches.clear()
        cls._notes.clear()

    @classmethod
    def register_watch(
        cls,
        vertical: str,
        owner_prompt: str,
        camera_name: str = "Main Camera",
        zone_name: str = "Primary Zone",
        language: str = "en",
        notify_channels: list[str] | None = None,
    ) -> dict[str, Any]:
        watch_id = f"watch-{uuid.uuid4().hex[:8]}"
        entry = {
            "watch_id": watch_id,
            "vertical": vertical.lower(),
            "owner_prompt": owner_prompt,
            "camera_name": camera_name,
            "zone_name": zone_name,
            "language": language,
            "notify_channels": notify_channels or ["whatsapp", "web_push", "dashboard"],
            "created_at": _utcnow_iso(),
            "active": True,
            "noted_count": 0,
        }
        cls._watches[watch_id] = entry
        return entry

    @classmethod
    def list_watches(cls, vertical: str | None = None) -> list[dict[str, Any]]:
        items = list(cls._watches.values())
        if vertical:
            items = [w for w in items if w["vertical"] == vertical.lower()]
        return items

    @classmethod
    def _match_prompt_triggers(
        cls,
        owner_prompt: str,
        actions_observed: list[str],
        pta: dict[str, Any],
        efficiency_eval: dict[str, Any],
    ) -> list[dict[str, str]]:
        p_low = owner_prompt.lower()
        act_low = " ".join(a.lower() for a in actions_observed)
        matched: list[dict[str, str]] = []

        for keywords, tag, sev, hint in PROMPT_TRIGGER_MAP:
            prompt_asks = any(k in p_low for k in keywords)
            action_hits = any(k in act_low for k in keywords)
            if prompt_asks and (action_hits or pta.get("people_count", 0) > 0 or pta.get("floor_anomaly_detected")):
                matched.append({
                    "tag": tag,
                    "severity": "critical" if action_hits and sev == "critical" else sev,
                    "hint": hint,
                    "evidence": ", ".join(actions_observed) if actions_observed else "person/object activity observed",
                })

        if not matched and (actions_observed or efficiency_eval.get("alert_level") != "ok"):
            matched.append({
                "tag": "custom_prompt_observation",
                "severity": efficiency_eval.get("alert_level", "medium"),
                "hint": (efficiency_eval.get("actions") or ["Review noted camera activity"])[0],
                "evidence": ", ".join(actions_observed) or "workforce/scene observation",
            })
        return matched

    @classmethod
    def process_video_sample(
        cls,
        vertical: str,
        owner_prompt: str,
        frames: list[np.ndarray],
        detections_per_frame: list[list[dict[str, Any]]] | None = None,
        actions_observed: list[str] | None = None,
        labor_present: int | None = None,
        camera_name: str = "Main Camera",
        zone_name: str = "Primary Zone",
        language: str = "en",
        watch_id: str | None = None,
        use_gemini: bool = False,
    ) -> dict[str, Any]:
        """Analyze one or more frames against the owner's prompt, note matching activities, and build Owner Report."""
        v = vertical.lower()
        tracker = ByteTracker()
        all_track_ids: set[int] = set()
        last_pta: dict[str, Any] = {"people_count": 0, "things_count": 0, "actions": [], "floor_anomaly_detected": False}

        for idx, frame in enumerate(frames):
            dets = (
                detections_per_frame[idx]
                if detections_per_frame and idx < len(detections_per_frame)
                else []
            )
            tracked = tracker.update([
                {"bbox": d.get("bbox", [0.1, 0.1, 0.3, 0.5]), "confidence": d.get("confidence", 0.8), "class_name": d.get("label", d.get("class_name", "person"))}
                for d in dets if d.get("bbox")
            ])
            for tr in tracked:
                all_track_ids.add(tr["track_id"])

            last_pta = analyze_people_things_actions(
                frame=frame,
                detections=dets,
                actions_observed=actions_observed,
            )

        eff_engine = WorkerEfficiencyEngine(v)
        n_workers = labor_present if labor_present is not None else max(1, last_pta["people_count"])
        headcount = eff_engine.get_headcount(n_workers)
        shift_rep = eff_engine.get_shift_report(n_workers=n_workers)
        prompt_eval = eff_engine.evaluate_custom_prompt(owner_prompt)

        triggers = cls._match_prompt_triggers(
            owner_prompt=owner_prompt,
            actions_observed=last_pta.get("actions", []),
            pta=last_pta,
            efficiency_eval=prompt_eval,
        )

        # Persist a structured activity note if any trigger or activity occurred
        note: dict[str, Any] | None = None
        if triggers:
            highest_sev = (
                "critical" if any(t["severity"] == "critical" for t in triggers)
                else "high" if any(t["severity"] == "high" for t in triggers)
                else "medium"
            )
            note = {
                "note_id": f"note-{uuid.uuid4().hex[:8]}",
                "watch_id": watch_id,
                "vertical": v,
                "camera_name": camera_name,
                "zone_name": zone_name,
                "owner_prompt": owner_prompt,
                "frames_analyzed": len(frames),
                "unique_tracked_ids": len(all_track_ids),
                "people_count": last_pta["people_count"],
                "things_count": last_pta["things_count"],
                "labor_present": headcount["present"],
                "team_efficiency_score": shift_rep["team_efficiency_score"],
                "actions_observed": last_pta.get("actions", []),
                "matched_triggers": triggers,
                "severity": highest_sev,
                "reported_to_owner": True,
                "acknowledged": False,
                "created_at": _utcnow_iso(),
            }
            cls._notes.append(note)
            if watch_id and watch_id in cls._watches:
                cls._watches[watch_id]["noted_count"] += 1

        pta_owner_report = build_owner_requirement_report(
            business_type=v,
            owner_requirement=owner_prompt,
            pta_result=last_pta,
            language=language,
            use_gemini=use_gemini,
        )

        whatsapp_text = (
            f"[{REPORT_HEADERS.get(language, REPORT_HEADERS['en'])}] "
            f"{v.upper()} | {camera_name} ({zone_name}) | "
            f"Prompt: {owner_prompt} | "
            f"People: {last_pta['people_count']}, Labor Present: {headcount['present']}, "
            f"Team Efficiency: {shift_rep['team_efficiency_score']}/100 | "
            f"Noted: {', '.join(t['tag'] for t in triggers) or 'none'}"
        )

        return {
            "vertical": v,
            "owner_prompt": owner_prompt,
            "activity_noted": note is not None,
            "note": note,
            "pta": last_pta,
            "headcount": headcount,
            "team_efficiency_score": shift_rep["team_efficiency_score"],
            "prompt_evaluation": prompt_eval,
            "owner_report": {
                **pta_owner_report,
                "header": REPORT_HEADERS.get(language, REPORT_HEADERS["en"]),
                "notified_owner": note is not None,
                "whatsapp_message": whatsapp_text,
                "web_push_payload": {
                    "title": f"CamTrack {v.title()} Alert ({note['severity'].upper()})" if note else f"CamTrack {v.title()} Update",
                    "body": triggers[0]["hint"] if triggers else "No matching issues noted.",
                    "tag": triggers[0]["tag"] if triggers else "ok",
                },
            },
        }

    @classmethod
    def list_notes(cls, vertical: str | None = None, unacknowledged_only: bool = False) -> list[dict[str, Any]]:
        notes = list(reversed(cls._notes))
        if vertical:
            notes = [n for n in notes if n["vertical"] == vertical.lower()]
        if unacknowledged_only:
            notes = [n for n in notes if not n["acknowledged"]]
        return notes

    @classmethod
    def acknowledge_note(cls, note_id: str) -> dict[str, Any] | None:
        for n in cls._notes:
            if n["note_id"] == note_id:
                n["acknowledged"] = True
                n["acknowledged_at"] = _utcnow_iso()
                return n
        return None

    @classmethod
    def build_owner_digest(cls, vertical: str | None = None, language: str = "en") -> dict[str, Any]:
        notes = cls.list_notes(vertical=vertical)
        critical = [n for n in notes if n["severity"] == "critical"]
        unack = [n for n in notes if not n["acknowledged"]]
        return {
            "header": REPORT_HEADERS.get(language, REPORT_HEADERS["en"]),
            "language": language,
            "vertical": vertical or "all",
            "total_noted_activities": len(notes),
            "critical_count": len(critical),
            "unacknowledged_count": len(unack),
            "watches_active": len(cls.list_watches(vertical=vertical)),
            "recent_notes": notes[:20],
            "generated_at": _utcnow_iso(),
        }
