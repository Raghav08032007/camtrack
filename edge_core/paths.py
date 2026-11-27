"""Configurable RTSP path pattern discovery ('Try common paths')."""

import json
from pathlib import Path
from typing import Any, Optional

from edge_core.crypto import build_rtsp_url, mask_rtsp_url
from edge_core.stream import test_connection

DEFAULT_PATTERNS_FILE = Path(__file__).parent / "rtsp_patterns.json"


def load_rtsp_patterns(patterns_path: Optional[Path] = None) -> dict[str, Any]:
    """Load configurable RTSP path patterns from JSON."""
    target = patterns_path or DEFAULT_PATTERNS_FILE
    with open(target, "r", encoding="utf-8") as fh:
        return json.load(fh)


def list_brands(patterns_path: Optional[Path] = None) -> list[dict[str, str]]:
    """Return available brand keys, labels, and verification notes."""
    data = load_rtsp_patterns(patterns_path)
    brands = data.get("brands", {})
    return [
        {
            "key": key,
            "label": info.get("label", key),
            "note": info.get("note", "verify per camera model"),
        }
        for key, info in brands.items()
    ]


def try_common_paths(
    ip: str,
    username: str = "",
    password: str = "",
    brand: str = "generic",
    port: int = 554,
    patterns_path: Optional[Path] = None,
    timeout_seconds: float = 3.5,
) -> dict[str, Any]:
    """Try common RTSP path patterns for a brand and report which one works.

    Never returns raw passwords in the response; URLs are masked.
    """
    data = load_rtsp_patterns(patterns_path)
    brands = data.get("brands", {})
    brand_key = brand.lower().strip() if brand else "generic"
    if brand_key not in brands:
        brand_key = "generic"

    brand_info = brands[brand_key]
    paths: list[str] = list(brand_info.get("paths", []))

    # Append generic fallbacks if a specific brand was chosen
    if brand_key != "generic":
        for p in brands.get("generic", {}).get("paths", []):
            if p not in paths:
                paths.append(p)

    attempts: list[dict[str, Any]] = []
    working_path: Optional[str] = None
    working_masked_url: Optional[str] = None
    working_meta: Optional[dict[str, Any]] = None

    for path in paths:
        candidate_url = build_rtsp_url(
            ip=ip.strip(),
            path=path,
            username=username,
            password=password,
            port=port,
        )
        res = test_connection(candidate_url, timeout_seconds=timeout_seconds)
        masked = mask_rtsp_url(candidate_url)
        attempts.append(
            {
                "path": path,
                "masked_url": masked,
                "success": res.success,
                "reason_code": res.reason_code,
                "fix_message": res.fix_message,
            }
        )
        if res.success:
            working_path = path
            working_masked_url = masked
            working_meta = {
                "width": res.width,
                "height": res.height,
                "fps": res.fps,
            }
            break
        # Stop early on auth failure so we don't lock out camera accounts
        if res.reason_code == "AUTH_FAILED":
            break

    return {
        "brand": brand_key,
        "note": brand_info.get("note", "verify per camera model"),
        "found": working_path is not None,
        "working_path": working_path,
        "working_masked_url": working_masked_url,
        "stream_info": working_meta,
        "attempts": attempts,
    }
