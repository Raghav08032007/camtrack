"""Pairing with the server. Kept apart from agent.py so the Windows setup needs no camera or AI libraries for it."""

import logging
from pathlib import Path
from typing import Any

import requests
import yaml

logger = logging.getLogger("camtrack.pairing")

DEFAULT_CONFIG: dict[str, Any] = {
    "agent_name": "Shop Edge Box",
    "detector": {"type": "onnx", "onnx_model_path": "models/yolox_nano.onnx", "confidence_threshold": 0.45},
    "sample_fps": 5.0,
    "cooldown_seconds": 30.0,
    "heartbeat_interval_seconds": 30,
    "config_refresh_seconds": 60,
    "queue_db_path": "edge_queue.db",
}


def pair_with_code(code: str, config_path: str, backend_url: str = "http://127.0.0.1:5050", server: str | None = None) -> dict[str, Any]:
    """Exchange a 6-char pairing code at /api/edge/pair and save api_key to config.yaml."""
    cfg_file = Path(config_path).resolve()
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    target_backend = (server or cfg.get("backend_url") or backend_url).rstrip("/")
    # The key this PC already has keeps it the same box, with its cameras. Only the server that issued it may see it.
    known = cfg.get("api_key") if (cfg.get("backend_url") or "").rstrip("/") == target_backend else None
    resp = requests.post(
        f"{target_backend}/api/edge/pair",
        json={"code": code.strip().upper(), "agent_name": cfg.get("agent_name", "Edge Box")},
        headers={"X-API-Key": known} if known else {},
        timeout=10,
    )
    if not resp.ok:
        try:
            err_msg = resp.json().get("error") or resp.text
        except Exception:
            err_msg = resp.text
        raise SystemExit(f"Pairing failed: {err_msg}")
    paired = resp.json()
    cfg["backend_url"] = target_backend
    cfg["api_key"] = paired["api_key"]
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    logger.info("Paired edge agent #%s and updated %s", paired["agent_id"], cfg_file)
    return {"paired": paired}
