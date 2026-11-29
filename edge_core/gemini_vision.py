"""Gemini 3.5/4 Multimodal CCTV Frame Analyzer & EN/TA/HI Copilot via official google-genai SDK."""

from __future__ import annotations

import base64
import os
from typing import Any

DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]


def _get_client():
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None
    from google import genai

    return genai.Client(api_key=api_key)


def analyze_cctv_frame_with_gemini(
    image_bytes: bytes,
    question: str = "Identify people, objects, safety hazards, or operational issues in this CCTV frame concisely.",
    vertical: str = "general",
) -> dict[str, Any]:
    """Analyze a CCTV JPEG frame using Gemini Interactions API with multi-model & offline fallback."""
    client = _get_client()
    if client is None:
        return {
            "provider": "offline_fallback",
            "online": False,
            "answer": "GEMINI_API_KEY is not configured; local YOLOX-S ONNX rules remain active.",
        }

    b64 = base64.b64encode(image_bytes).decode("ascii")
    prompt = f"[Vertical: {vertical}] {question}"
    last_err = ""
    for model in DEFAULT_MODELS:
        try:
            res = client.interactions.create(
                model=model,
                input=[
                    {"type": "text", "text": prompt},
                    {"type": "image", "data": b64, "mime_type": "image/jpeg"},
                ],
                store=False,
            )
            return {
                "provider": "gemini",
                "online": True,
                "model": model,
                "answer": (res.output_text or "").strip() or "Frame analyzed.",
            }
        except Exception as exc:
            last_err = str(exc)
            continue

    return {
        "provider": "offline_fallback",
        "online": False,
        "answer": "Gemini models temporarily busy; local YOLOX-S ONNX detector remains active.",
        "error": last_err,
    }


def ask_gemini_copilot(
    question: str,
    telemetry_summary: str,
    language: str = "en",
) -> dict[str, Any]:
    """Conversational EN/TA/HI Owner Copilot powered by Gemini Interactions API."""
    client = _get_client()
    if client is None:
        return {
            "provider": "offline_fallback",
            "online": False,
            "language": language,
            "answer": telemetry_summary,
        }

    lang_name = {"en": "English", "ta": "Tamil", "hi": "Hindi"}.get(language, "English")
    prompt = (
        f"You are CamTrack AI Operations Copilot. Answer concisely in {lang_name} "
        f"using this live site telemetry:\n{telemetry_summary}\n\nOwner Question: {question}"
    )
    last_err = ""
    for model in DEFAULT_MODELS:
        try:
            res = client.interactions.create(model=model, input=prompt, store=False)
            return {
                "provider": "gemini",
                "online": True,
                "model": model,
                "language": language,
                "answer": (res.output_text or "").strip() or telemetry_summary,
            }
        except Exception as exc:
            last_err = str(exc)
            continue

    return {
        "provider": "offline_fallback",
        "online": False,
        "language": language,
        "answer": telemetry_summary,
        "error": last_err,
    }
