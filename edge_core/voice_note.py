"""Shift handover note text (EN / TA / HI), built only from counted events and camera status.

No audio is produced: CamTrack has no text-to-speech engine yet."""

from __future__ import annotations

from typing import Any


def build_shift_handover_script(
    org_name: str,
    total_events: int,
    high_severity: int,
    cameras_online: int,
    cameras_total: int,
    lang: str = "en",
) -> dict[str, Any]:
    """Build a concise shift-handover script in English, Tamil, or Hindi."""
    lang = (lang or "en").lower()
    if lang == "ta":
        text = (
            f"{org_name} ஷிப்ட் சுருக்கம்: {cameras_total} கேமராக்களில் {cameras_online} ஆன்லைன். "
            f"மொத்த நிகழ்வுகள் {total_events}, அவசர எச்சரிக்கைகள் {high_severity}."
        )
    elif lang == "hi":
        text = (
            f"{org_name} शिफ्ट रिपोर्ट: {cameras_total} में से {cameras_online} कैमरे ऑनलाइन हैं। "
            f"कुल {total_events} घटनाएं और {high_severity} गंभीर अलर्ट।"
        )
    else:
        lang = "en"
        text = (
            f"{org_name} shift handover: {cameras_online} of {cameras_total} cameras online. "
            f"{total_events} total events, {high_severity} high-severity alerts."
        )

    return {
        "language": lang,
        "script": text,
        "estimated_duration_sec": max(5, round(len(text.split()) / 2.2)),
    }

