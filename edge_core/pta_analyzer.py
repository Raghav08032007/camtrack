"""Unified People + Things + Actions (PTA) Edge Analyzer & Requirement-Aware Business Owner Reporter."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from edge_core.gemini_vision import ask_gemini_copilot

PERSON_LABELS = {"person"}
THING_LABELS = {"car", "truck", "bus", "motorcycle", "bicycle", "bottle", "cup", "backpack", "handbag", "suitcase", "box", "crate"}


def analyze_people_things_actions(
    frame: np.ndarray | None,
    detections: list[dict[str, Any]],
    actions_observed: list[str] | None = None,
    ocr_text: str = "",
) -> dict[str, Any]:
    """Classify Edge AI outputs into People, Things (Objects/OCR/Spills), and Actions."""
    people: list[dict[str, Any]] = []
    things: list[dict[str, Any]] = []

    for det in detections:
        lbl = str(det.get("label") or det.get("class_name") or "object").lower()
        entry = {"label": lbl, "confidence": float(det.get("confidence", 0.0)), "bbox": det.get("bbox", [])}
        if lbl in PERSON_LABELS:
            people.append(entry)
        else:
            things.append(entry)

    # Anomalib-style simple visual spill/high-saturation patch check on lower floor region
    floor_anomaly = False
    if frame is not None and frame.size > 0:
        h = frame.shape[0]
        floor_roi = frame[int(h * 0.6):, :]
        if floor_roi.size > 0:
            hsv = cv2.cvtColor(floor_roi, cv2.COLOR_BGR2HSV)
            sat_ratio = float(np.mean(hsv[:, :, 1] > 160))
            if sat_ratio > 0.25:
                floor_anomaly = True

    actions = list(actions_observed or [])
    if floor_anomaly and "floor_spill_anomaly" not in actions:
        actions.append("floor_spill_anomaly")
    if len(people) > 0 and not actions:
        actions.append("person_present_in_zone")

    return {
        "people_count": len(people),
        "people": people,
        "things_count": len(things),
        "things": things,
        "ocr_text": ocr_text,
        "floor_anomaly_detected": floor_anomaly,
        "actions": actions,
    }


def build_owner_requirement_report(
    business_type: str,
    owner_requirement: str,
    pta_result: dict[str, Any],
    language: str = "en",
    use_gemini: bool = True,
) -> dict[str, Any]:
    """Synthesize People + Things + Actions into a requirement-matched Business Owner Report."""
    people_n = pta_result.get("people_count", 0)
    things_n = pta_result.get("things_count", 0)
    actions = pta_result.get("actions") or []
    ocr = pta_result.get("ocr_text") or ""

    telemetry = (
        f"Business: {business_type} | People: {people_n} | Things: {things_n} | "
        f"Actions: {', '.join(actions) or 'none'} | OCR: {ocr or 'none'} | "
        f"Floor Anomaly: {pta_result.get('floor_anomaly_detected', False)}"
    )

    if use_gemini:
        cop = ask_gemini_copilot(
            question=f"Owner Requirement: {owner_requirement}. Summarize what People, Things, and Actions were observed and any risk.",
            telemetry_summary=telemetry,
            language=language,
        )
        if cop.get("online"):
            return {
                "business_type": business_type,
                "owner_requirement": owner_requirement,
                "language": language,
                "provider": cop.get("model", "gemini"),
                "pta": pta_result,
                "owner_report": cop["answer"],
            }

    templates = {
        "en": f"[{business_type.upper()} REPORT] Requirement '{owner_requirement}': Detected {people_n} person(s), {things_n} object(s), actions={actions}.",
        "ta": f"[{business_type.upper()} அறிக்கை] தேவை '{owner_requirement}': {people_n} நபர்(கள்), {things_n} பொருள்(கள்), செயல்கள்={actions}.",
        "hi": f"[{business_type.upper()} रिपोर्ट] आवश्यकता '{owner_requirement}': {people_n} व्यक्ति, {things_n} वस्तुएं, गतिविधियां={actions}।",
    }
    return {
        "business_type": business_type,
        "owner_requirement": owner_requirement,
        "language": language,
        "provider": "deterministic",
        "pta": pta_result,
        "owner_report": templates.get(language, templates["en"]),
    }
