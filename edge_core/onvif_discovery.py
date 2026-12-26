"""Backward-compatible wrapper: ONVIF WS-Discovery on the local LAN (see edge_core.discovery)."""

from typing import Any

from edge_core.discovery import ws_discover


def discover_onvif_cameras(timeout_seconds: float = 2.0) -> list[dict[str, Any]]:
    return [{"ip": d["ip"], "xaddrs": d["xaddrs"], "onvif_id": d["onvif_id"], "name": d["scope_name"]}
            for d in ws_discover(timeout_seconds)]
