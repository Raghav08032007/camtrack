"""Phase 3: VAPID Web Push subscription manager & VLM alert summarizer."""

from __future__ import annotations

from typing import Any

from edge_core.gemini_vision import analyze_cctv_frame_with_gemini

_PUSH_SUBSCRIPTIONS: dict[int, list[dict[str, Any]]] = {}


def register_push_subscription(org_id: int, subscription: dict[str, Any]) -> dict[str, Any]:
    subs = _PUSH_SUBSCRIPTIONS.setdefault(org_id, [])
    endpoint = str(subscription.get("endpoint") or "")
    if endpoint and not any(s.get("endpoint") == endpoint for s in subs):
        subs.append(subscription)
    return {"org_id": org_id, "subscriptions_count": len(subs), "registered": bool(endpoint)}


def build_push_notification(title: str, body: str, event_id: int | None = None, severity: str = "high") -> dict[str, Any]:
    return {
        "title": title,
        "body": body,
        "severity": severity,
        "event_id": event_id,
        "icon": "/images/hero-vision.jpg",
        "click_action": "/events",
    }


def list_push_subscriptions(org_id: int) -> list[dict[str, Any]]:
    return list(_PUSH_SUBSCRIPTIONS.get(org_id, []))


def summarize_alert_with_vlm(
    snapshot_bytes: bytes | None,
    event_type: str,
    camera_name: str,
    vertical: str = "general",
) -> dict[str, Any]:
    """Generate a concise 1-line VLM alert summary using Gemini, with deterministic fallback."""
    if snapshot_bytes:
        res = analyze_cctv_frame_with_gemini(
            snapshot_bytes,
            question=f"Summarize this '{event_type}' alert from camera '{camera_name}' in 1 concise sentence.",
            vertical=vertical,
        )
        if res.get("online"):
            return {"summary": res["answer"], "provider": res.get("model", "gemini"), "online": True}
    return {
        "summary": f"{event_type.replace('_', ' ').title()} detected on {camera_name}.",
        "provider": "deterministic",
        "online": False,
    }
