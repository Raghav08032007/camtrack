"""Optional local VLM / LLM adapter for JustVugg/colibri (`coli serve` OpenAI-compatible API)."""

from __future__ import annotations

import base64
import json
import os
from typing import Any
from urllib import request as urlrequest


def _colibri_config() -> tuple[str, str]:
    base_url = (os.getenv("COLIBRI_BASE_URL") or "http://127.0.0.1:8080/v1").rstrip("/")
    model = os.getenv("COLIBRI_MODEL") or "local-vlm"
    return base_url, model


def _post_chat_completions(payload: dict[str, Any], base_url: str, timeout: float = 12.0) -> dict[str, Any]:
    req = urlrequest.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlrequest.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def verify_snapshot_with_colibri(
    image_bytes: bytes,
    question: str = "Describe any safety, theft, fire, or operational issue visible in this CCTV frame.",
    base_url: str | None = None,
    model: str | None = None,
    timeout: float = 12.0,
) -> dict[str, Any]:
    """Send an alert snapshot (inline base64 JPEG) to local Colibri VLM (`coli serve`) with safe fallback."""
    cfg_url, cfg_model = _colibri_config()
    url = (base_url or cfg_url).rstrip("/")
    mdl = model or cfg_model

    b64 = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": mdl,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
        "max_tokens": 220,
        "temperature": 0.2,
    }
    try:
        data = _post_chat_completions(payload, url, timeout=timeout)
        answer = (data.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
        return {
            "provider": "colibri",
            "online": True,
            "model": mdl,
            "base_url": url,
            "answer": answer or "No description returned.",
        }
    except Exception as exc:
        return {
            "provider": "offline_fallback",
            "online": False,
            "model": mdl,
            "base_url": url,
            "answer": "Colibri local VLM server (coli serve) is offline; deterministic edge rules remain active.",
            "error": str(exc),
        }


def ask_colibri_copilot(
    question: str,
    context_summary: str,
    language: str = "en",
    base_url: str | None = None,
    model: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Query local Colibri LLM/VLM for conversational EN/TA/HI owner answers with safe fallback."""
    cfg_url, cfg_model = _colibri_config()
    url = (base_url or cfg_url).rstrip("/")
    mdl = model or cfg_model

    lang_label = {"en": "English", "ta": "Tamil", "hi": "Hindi"}.get(language, "English")
    payload = {
        "model": mdl,
        "messages": [
            {
                "role": "system",
                "content": f"You are CamTrack AI Copilot. Answer concisely in {lang_label} using the live site telemetry.",
            },
            {
                "role": "user",
                "content": f"Telemetry:\n{context_summary}\n\nQuestion: {question}",
            },
        ],
        "max_tokens": 220,
        "temperature": 0.2,
    }
    try:
        data = _post_chat_completions(payload, url, timeout=timeout)
        answer = (data.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
        return {"provider": "colibri", "online": True, "language": language, "answer": answer}
    except Exception as exc:
        return {
            "provider": "offline_fallback",
            "online": False,
            "language": language,
            "answer": context_summary,
            "error": str(exc),
        }
