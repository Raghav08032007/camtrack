"""Plain-language custom event watcher (Spot AI parity, no Flask imports)."""

from __future__ import annotations

import re
from typing import Any


def evaluate_watch_prompt(
    prompt: str,
    detections: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Evaluate a plain-language monitoring rule against current detections & context.
    Examples:
      - "Alert if more than 3 people in queue"
      - "Alert if vehicle enters after hours"
      - "Alert if person without helmet"
    """
    p = (prompt or "").strip().lower()
    ctx = context or {}

    people = [d for d in detections if str(d.get("label", "")).lower() == "person"]
    vehicles = [d for d in detections if str(d.get("label", "")).lower() in ("car", "truck", "bike", "vehicle")]

    # Extract numeric threshold if present (e.g. "more than 3", "> 4", "at least 2")
    num_match = re.search(r"(\d+)", p)
    threshold = int(num_match.group(1)) if num_match else 1

    triggered = False
    reason = "Condition not met."

    if any(w in p for w in ("people", "person", "crowd", "queue", "customer")):
        if any(w in p for w in ("more than", "over", "above", ">")):
            triggered = len(people) > threshold
        else:
            triggered = len(people) >= threshold
        if triggered:
            reason = f"Detected {len(people)} person(s) matching prompt '{prompt}'."
    elif any(w in p for w in ("vehicle", "truck", "car", "bike")):
        triggered = len(vehicles) >= threshold
        if triggered:
            reason = f"Detected {len(vehicles)} vehicle(s) matching prompt '{prompt}'."
    elif any(w in p for w in ("helmet", "vest", "ppe")):
        missing_ppe = bool(ctx.get("ppe_missing", False))
        triggered = missing_ppe or (len(people) > 0 and ctx.get("helmet_ok") is False)
        if triggered:
            reason = f"PPE non-compliance matching prompt '{prompt}'."
    elif any(w in p for w in ("after hours", "night", "closed")):
        triggered = bool(ctx.get("after_hours", False)) and len(detections) > 0
        if triggered:
            reason = f"After-hours activity ({len(detections)} object(s)) matching prompt '{prompt}'."

    return {
        "prompt": prompt,
        "triggered": triggered,
        "people_count": len(people),
        "vehicle_count": len(vehicles),
        "reason": reason,
    }
