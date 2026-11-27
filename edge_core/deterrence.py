"""Active deterrence controller: siren, strobe, and speaker talk-down webhook/relay."""

from __future__ import annotations

import json
from typing import Any
from urllib import request as urlrequest


VALID_ACTIONS = {"siren", "strobe", "talk_down"}


def trigger_deterrence_action(
    camera_name: str,
    action: str = "siren",
    message: str = "Warning: You are being recorded. Please leave the restricted area.",
    webhook_url: str = "",
    duration_seconds: int = 10,
) -> dict[str, Any]:
    """
    Trigger an active deterrence device (siren / strobe / talk_down).
    If webhook_url is provided, dispatches an HTTP POST; otherwise runs in safe dry-run mode.
    """
    act = (action or "siren").strip().lower()
    if act not in VALID_ACTIONS:
        raise ValueError(f"Unsupported deterrence action '{act}'. Choose from {sorted(VALID_ACTIONS)}.")

    dispatched = False
    delivery_mode = "dry_run"
    error_detail = None

    if webhook_url:
        payload = json.dumps({
            "camera_name": camera_name,
            "action": act,
            "message": message if act == "talk_down" else "",
            "duration_seconds": max(1, min(int(duration_seconds), 60)),
        }).encode("utf-8")
        try:
            req = urlrequest.Request(
                webhook_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlrequest.urlopen(req, timeout=3.0) as resp:
                dispatched = 200 <= resp.status < 300
                delivery_mode = "webhook"
        except Exception as exc:
            error_detail = str(exc)
            delivery_mode = "webhook_failed"

    return {
        "camera_name": camera_name,
        "action": act,
        "duration_seconds": max(1, min(int(duration_seconds), 60)),
        "message": message if act == "talk_down" else None,
        "dispatched": dispatched,
        "delivery_mode": delivery_mode,
        "error": error_detail,
    }
