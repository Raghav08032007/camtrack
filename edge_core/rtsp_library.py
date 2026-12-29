"""Brand library of RTSP stream paths, tried in order until video is confirmed.

Every pattern records where it came from:
  vendor_doc  - published by the manufacturer (URL in `source`)
  secondary   - consistent across third-party guides; no vendor page found
  unverified  - commonly seen; not checked against any document

ONVIF GetStreamUri (edge_core.onvif_client) is always tried before this library,
because it asks the camera itself for its path.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import quote, unquote

BRANDS: list[dict[str, Any]] = [
    {
        "id": "hikvision",
        "name": "Hikvision (IP camera / NVR)",
        "match": ["hikvision", "hik", "hikvision-webs"],
        "port": 554,
        "paths": [
            {"main": "/Streaming/Channels/{channel}01", "sub": "/Streaming/Channels/{channel}02", "verified": "vendor_doc",
             "source": "https://us-legacy.hikvision.com/sites/default/files/tb/tb_rtsp_and_http_urls_120915us.pdf"},
            {"main": "/ISAPI/Streaming/Channels/{channel}01", "sub": "/ISAPI/Streaming/Channels/{channel}02", "verified": "vendor_doc",
             "source": "https://www.hikvision.com/content/dam/hikvision/vn/webinar/Thang3_Hikvision_Tich_Hop_He_Thong_Overview-of-3rd-Party-Integration.pdf"},
        ],
    },
    {
        "id": "dahua",
        "name": "Dahua / CP Plus (IP camera, NVR, XVR)",
        "match": ["dahua", "cp plus", "cpplus", "cp-plus", "amcrest", "lorex"],
        "port": 554,
        "paths": [
            {"main": "/cam/realmonitor?channel={channel}&subtype=0", "sub": "/cam/realmonitor?channel={channel}&subtype=1",
             "verified": "secondary", "source": "https://www.smartrtsp.com/guides/dahua-nvr-rtsp-channel-subtype"},
        ],
    },
    {
        "id": "tplink",
        "name": "TP-Link Tapo / VIGI",
        "match": ["tp-link", "tplink", "tapo", "vigi"],
        "port": 554,
        "paths": [
            {"main": "/stream1", "sub": "/stream2", "verified": "vendor_doc", "source": "https://www.tp-link.com/support/faq/4465/"},
        ],
    },
    {
        "id": "axis",
        "name": "Axis",
        "match": ["axis"],
        "port": 554,
        "paths": [
            {"main": "/axis-media/media.amp", "sub": "/axis-media/media.amp?resolution=640x360", "verified": "vendor_doc",
             "source": "https://developer.axis.com/video-streaming-and-recording/video-streaming/reference/rtsp-endpoints/"},
        ],
    },
    {
        "id": "reolink",
        "name": "Reolink",
        "match": ["reolink"],
        "port": 554,
        "paths": [
            {"main": "/Preview_{channel:02d}_main", "sub": "/Preview_{channel:02d}_sub", "verified": "vendor_doc",
             "source": "https://support.reolink.com/hc/en-us/articles/900000630706-Introduction-to-RTSP/"},
            {"main": "/h264Preview_{channel:02d}_main", "sub": "/h264Preview_{channel:02d}_sub", "verified": "vendor_doc",
             "source": "https://m.reolink.com/wp-content/uploads/2017/01/Reolink-CGI-command-v1.61.pdf"},
        ],
    },
    {
        "id": "uniview",
        "name": "Uniview",
        "match": ["uniview", "unv"],
        "port": 554,
        "paths": [{"main": "/media/video1", "sub": "/media/video2", "verified": "unverified", "source": ""}],
    },
    {
        "id": "ezviz",
        "name": "Ezviz",
        "match": ["ezviz"],
        "port": 554,
        "paths": [
            {"main": "/h264_stream", "sub": "/h264_stream", "verified": "unverified", "source": ""},
            {"main": "/Streaming/Channels/{channel}01", "sub": "/Streaming/Channels/{channel}02", "verified": "unverified", "source": ""},
        ],
    },
    {
        "id": "android_ip_webcam",
        "name": "Android phone (IP Webcam app)",
        "match": ["ip webcam"],
        "port": 8080,
        "paths": [{"main": "/h264_ulaw.sdp", "sub": "/h264_ulaw.sdp", "verified": "unverified", "source": ""}],
    },
]

GENERIC_PATHS: list[dict[str, str]] = [
    {"main": "/", "sub": "/", "verified": "unverified", "source": ""},
    {"main": "/live", "sub": "/live", "verified": "unverified", "source": ""},
    {"main": "/stream1", "sub": "/stream2", "verified": "unverified", "source": ""},
    {"main": "/h264", "sub": "/h264", "verified": "unverified", "source": ""},
    {"main": "/live/ch00_0", "sub": "/live/ch00_1", "verified": "unverified", "source": ""},
    {"main": "/onvif1", "sub": "/onvif2", "verified": "unverified", "source": ""},
]


def brand_by_id(brand_id: str) -> Optional[dict[str, Any]]:
    return next((b for b in BRANDS if b["id"] == brand_id), None)


def match_brand(hint: Optional[str]) -> Optional[dict[str, Any]]:
    """Map a manufacturer string (ONVIF, RTSP Server header) to a brand entry."""
    if not hint:
        return None
    low = hint.lower()
    for brand in BRANDS:
        if any(m in low for m in brand["match"]):
            return brand
    return None


def _fmt(template: str, channel: int) -> str:
    return template.format(channel=int(channel))


def candidate_paths(
    brand_hint: Optional[str] = None, channel: int = 1, stream: str = "main", max_paths: int = 12
) -> list[dict[str, str]]:
    """Ordered, de-duplicated stream paths: matched brand first, then vendor-documented, then the rest."""
    stream = "sub" if stream == "sub" else "main"
    brand = brand_by_id(brand_hint) if brand_hint and brand_by_id(brand_hint) else match_brand(brand_hint)
    ordered: list[tuple[str, dict[str, str]]] = []
    if brand:
        ordered += [(brand["id"], p) for p in brand["paths"]]
    rank = {"vendor_doc": 0, "secondary": 1, "unverified": 2}
    others = [(b["id"], p) for b in BRANDS if b is not brand for p in b["paths"]]
    others.sort(key=lambda bp: rank.get(bp[1]["verified"], 3))
    ordered += others + [("generic", p) for p in GENERIC_PATHS]

    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for brand_id, p in ordered:
        path = _fmt(p[stream], channel)
        if path in seen:
            continue
        seen.add(path)
        out.append({"brand": brand_id, "path": path, "verified": p["verified"], "source": p["source"]})
        if len(out) >= max_paths:
            break
    return out


def build_url(ip: str, path: str, username: str = "", password: str = "", port: int | str = 554, scheme: str = "rtsp") -> str:
    """Build a stream URL with percent-encoded credentials (passwords may contain @ : / # ?)."""
    host = ip.strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    auth = ""
    if username:
        auth = quote(username, safe="") + (":" + quote(password, safe="") if password else "") + "@"
    if not path.startswith("/"):
        path = "/" + path
    return f"{scheme}://{auth}{host}:{int(port)}{path}"


# The host is an IPv4 address, so the login ends at the last "@" before it even when a password that was
# pasted unencoded contains @ : / or #.
_LINK_RX = re.compile(r"^rtsp://(?:(?P<login>.*)@)?(?P<ip>\d{1,3}(?:\.\d{1,3}){3})(?::(?P<port>\d{1,5}))?(?P<path>/.*)?$",
                      re.IGNORECASE)


def parse_stream_link(link: str) -> Optional[dict[str, Any]]:
    """Split a pasted rtsp:// link into ip, port, path, username and password. None when it is not usable."""
    m = _LINK_RX.match(str(link or "").strip())
    if not m or any(c.isspace() for c in m["path"] or "") or not 1 <= int(m["port"] or 554) <= 65535:
        return None
    user, _, password = (m["login"] or "").partition(":")
    return {"ip": m["ip"], "port": int(m["port"] or 554), "path": m["path"] or "/",
            "username": unquote(user), "password": unquote(password)}


def public_library() -> list[dict[str, Any]]:
    """Brand list for the onboarding UI (no templates hidden, sources included)."""
    return [
        {
            "id": b["id"],
            "name": b["name"],
            "default_port": b["port"],
            "paths": [{"main": p["main"], "sub": p["sub"], "verified": p["verified"], "source": p["source"]} for p in b["paths"]],
        }
        for b in BRANDS
    ]
