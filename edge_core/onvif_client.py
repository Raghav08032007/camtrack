"""Small ONVIF client (Profile S): device info and stream URI, using plain SOAP over HTTP.

No third-party ONVIF library is used: onvif-zeep is unmaintained and pulls in
zeep/lxml for four calls. Operations used (ONVIF Core / Media specs):
  Device: GetSystemDateAndTime (no auth), GetDeviceInformation, GetCapabilities
  Media:  GetProfiles, GetStreamUri (StreamType RTP-Unicast, Transport RTSP)
Auth: WS-Security UsernameToken with PasswordDigest
  Base64(SHA1(nonce + created + password)), with `created` shifted by the camera's
  clock offset because many cameras reject tokens when clocks disagree.
"""

from __future__ import annotations

import base64
import hashlib
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

NS_DEVICE = "http://www.onvif.org/ver10/device/wsdl"
NS_MEDIA = "http://www.onvif.org/ver10/media/wsdl"
NS_SCHEMA = "http://www.onvif.org/ver10/schema"
MAX_RESPONSE_BYTES = 512 * 1024


class OnvifError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code  # AUTH_FAILED | UNREACHABLE | PROTOCOL


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(root: ET.Element, name: str) -> Optional[ET.Element]:
    for el in root.iter():
        if _local(el.tag) == name:
            return el
    return None


def _findall(root: ET.Element, name: str) -> list[ET.Element]:
    return [el for el in root.iter() if _local(el.tag) == name]


def _text(root: Optional[ET.Element], name: str) -> str:
    if root is None:
        return ""
    el = _find(root, name)
    return (el.text or "").strip() if el is not None else ""


def security_header(username: str, password: str, offset: timedelta = timedelta(0), nonce: Optional[bytes] = None) -> str:
    nonce = nonce or os.urandom(16)
    created = (datetime.now(timezone.utc) + offset).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return (
        '<s:Header><wsse:Security s:mustUnderstand="1" '
        'xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd" '
        'xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
        f"<wsse:UsernameToken><wsse:Username>{_xml_escape(username)}</wsse:Username>"
        '<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
        f"{digest}</wsse:Password>"
        '<wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-soap-message-security-1.0#Base64Binary">'
        f"{base64.b64encode(nonce).decode()}</wsse:Nonce>"
        f"<wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security></s:Header>"
    )


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


class OnvifClient:
    def __init__(self, xaddr: str, username: str = "", password: str = "", timeout: float = 4.0) -> None:
        self.xaddr = xaddr
        self.username = username
        self.password = password
        self.timeout = timeout
        self.offset = timedelta(0)
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _post(self, url: str, body: str, auth: bool = True) -> ET.Element:
        header = security_header(self.username, self.password, self.offset) if (auth and self.username) else ""
        envelope = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
            f"{header}<s:Body>{body}</s:Body></s:Envelope>"
        ).encode()
        req = urllib.request.Request(url, data=envelope, headers={"Content-Type": "application/soap+xml; charset=utf-8"}, method="POST")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = resp.read(MAX_RESPONSE_BYTES)
        except urllib.error.HTTPError as exc:
            data = exc.read(MAX_RESPONSE_BYTES) if exc.fp else b""
            if exc.code in (401, 403) or b"NotAuthorized" in data or b"FailedAuthentication" in data:
                raise OnvifError("AUTH_FAILED", "Camera rejected the username or password") from None
            if exc.code != 500:
                raise OnvifError("PROTOCOL", f"HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError, TimeoutError):
            raise OnvifError("UNREACHABLE", "ONVIF service did not answer") from None
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            raise OnvifError("PROTOCOL", "Invalid SOAP response") from None
        fault = _find(root, "Fault")
        if fault is not None:
            text = ET.tostring(fault, encoding="unicode")
            if "NotAuthorized" in text or "FailedAuthentication" in text or ("Sender" in text and "auth" in text.lower()):
                raise OnvifError("AUTH_FAILED", "Camera rejected the username or password")
            raise OnvifError("PROTOCOL", "SOAP fault")
        return root

    def sync_clock(self) -> None:
        """Measure camera clock offset (GetSystemDateAndTime needs no auth)."""
        try:
            root = self._post(self.xaddr, f'<GetSystemDateAndTime xmlns="{NS_DEVICE}"/>', auth=False)
        except OnvifError:
            return
        utc = _find(root, "UTCDateTime")
        if utc is None:
            return
        try:
            d = datetime(
                int(_text(utc, "Year")), int(_text(utc, "Month")), int(_text(utc, "Day")),
                int(_text(utc, "Hour")), int(_text(utc, "Minute")), int(_text(utc, "Second")), tzinfo=timezone.utc,
            )
            self.offset = d - datetime.now(timezone.utc)
        except ValueError:
            pass

    def device_information(self) -> dict[str, str]:
        root = self._post(self.xaddr, f'<GetDeviceInformation xmlns="{NS_DEVICE}"/>')
        return {k: _text(root, k) for k in ("Manufacturer", "Model", "FirmwareVersion", "SerialNumber", "HardwareId")}

    def media_xaddr(self) -> str:
        root = self._post(self.xaddr, f'<GetCapabilities xmlns="{NS_DEVICE}"><Category>Media</Category></GetCapabilities>')
        media = _find(root, "Media")
        addr = _text(media, "XAddr") if media is not None else ""
        return addr or self.xaddr

    def profiles(self, media_url: str) -> list[dict[str, Any]]:
        root = self._post(media_url, f'<GetProfiles xmlns="{NS_MEDIA}"/>')
        out = []
        for prof in _findall(root, "Profiles"):
            res = _find(prof, "Resolution")
            out.append({
                "token": prof.attrib.get("token", ""),
                "name": _text(prof, "Name"),
                "width": int(_text(res, "Width") or 0) if res is not None else 0,
                "height": int(_text(res, "Height") or 0) if res is not None else 0,
            })
        return out

    def stream_uri(self, media_url: str, profile_token: str) -> str:
        body = (
            f'<GetStreamUri xmlns="{NS_MEDIA}"><StreamSetup>'
            f'<Stream xmlns="{NS_SCHEMA}">RTP-Unicast</Stream>'
            f'<Transport xmlns="{NS_SCHEMA}"><Protocol>RTSP</Protocol></Transport>'
            f"</StreamSetup><ProfileToken>{_xml_escape(profile_token)}</ProfileToken></GetStreamUri>"
        )
        root = self._post(media_url, body)
        return _text(root, "Uri")


def resolve_stream(xaddr: str, username: str, password: str, stream: str = "main", timeout: float = 4.0) -> dict[str, Any]:
    """Ask an ONVIF camera for its RTSP URI. `stream`: main = largest profile, sub = smallest.

    Raises OnvifError. The returned `rtsp_uri` carries no credentials.
    """
    client = OnvifClient(xaddr, username, password, timeout=timeout)
    client.sync_clock()
    info = client.device_information()  # first authenticated call: fails fast on a wrong password
    media = client.media_xaddr()
    # Cameras often report a LAN-internal hostname; keep the host we actually reached.
    media = _rehost(media, xaddr)
    profiles = client.profiles(media)
    if not profiles:
        raise OnvifError("PROTOCOL", "Camera reported no media profiles")
    ranked = sorted(profiles, key=lambda p: p["width"] * p["height"], reverse=(stream != "sub"))
    chosen = ranked[0]
    uri = client.stream_uri(media, chosen["token"])
    if not uri:
        raise OnvifError("PROTOCOL", "Camera returned no stream URI")
    return {"device": info, "profile": chosen, "profiles": profiles, "rtsp_uri": _rehost(uri, xaddr, keep_port=True)}


def _rehost(url: str, reached: str, keep_port: bool = True) -> str:
    """Replace the host in `url` with the host of `reached` (cameras behind NAT report wrong IPs)."""
    p, r = urlparse(url), urlparse(reached)
    if not p.hostname or not r.hostname or p.hostname == r.hostname:
        return url
    port = f":{p.port}" if (keep_port and p.port) else ""
    netloc = (p.netloc.rsplit("@", 1)[0] + "@" if "@" in p.netloc else "") + f"{r.hostname}{port}"
    return p._replace(netloc=netloc).geturl()
