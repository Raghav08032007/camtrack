"""Minimal RTSP client: OPTIONS and DESCRIBE with Basic/Digest auth (RFC 2326 / RFC 2617).

Used to find a working stream path quickly and to tell apart a wrong password
(401 after sending credentials), an unknown path (404) and an unreachable device,
without opening a video decoder for every guess.

Lockout safety: each DESCRIBE sends credentials at most once. Callers must stop
trying paths after the first AUTH_FAILED (many NVRs lock the account after a few
failed logins).
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import socket
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import unquote, urlparse

USER_AGENT = "CamTrack-Edge/1.1"


@dataclass
class RtspResponse:
    status: Optional[int]  # None when no RTSP response was received
    reason: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    error: Optional[str] = None  # UNREACHABLE | TIMEOUT | PROTOCOL
    auth_sent: bool = False

    @property
    def server(self) -> str:
        return self.headers.get("server", "")


def _split(url: str) -> tuple[str, int, str, str, str]:
    p = urlparse(url)
    host = p.hostname or ""
    port = p.port or 554
    user = unquote(p.username or "")
    pw = unquote(p.password or "")
    path = p.path or "/"
    if p.params:
        path += ";" + p.params
    if p.query:
        path += "?" + p.query
    hostpart = f"[{host}]" if ":" in host else host
    clean = f"{p.scheme}://{hostpart}:{port}{path}"
    return host, port, user, pw, clean


def _recv_response(sock: socket.socket) -> tuple[int, str, dict[str, str]]:
    """Read one final RTSP response. Interim 1xx replies (some cameras send "100 Continue" before the
    real answer) are skipped; if nothing follows them, the 1xx is returned as is."""
    data = b""
    last: tuple[int, str, dict[str, str]] | None = None
    for _ in range(5):
        closed = False
        while b"\r\n\r\n" not in data:
            try:
                chunk = sock.recv(4096)
            except (socket.timeout, TimeoutError):
                if last is not None:  # interim reply, then silence: the device is alive, report what it said
                    return last
                raise
            if not chunk:
                closed = True
                break
            data += chunk
            if len(data) > 65536:
                break
        if b"\r\n\r\n" not in data and last is not None:
            return last
        head, _, data = data.partition(b"\r\n\r\n")
        lines = head.decode("utf-8", errors="replace").split("\r\n")
        m = re.match(r"RTSP/\d\.\d\s+(\d{3})\s*(.*)", lines[0] if lines else "")
        if not m:
            if last is not None:
                return last
            raise ValueError("not an RTSP response")
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                # keep the first WWW-Authenticate (Digest preferred below)
                if k == "www-authenticate" and k in headers:
                    if "digest" in v.lower() and "digest" not in headers[k].lower():
                        headers[k] = v.strip()
                    continue
                headers[k] = v.strip()
        status = int(m.group(1))
        last = (status, m.group(2).strip(), headers)
        if not 100 <= status < 200 or closed:
            return last
    return last  # type: ignore[return-value]


def _parse_challenge(value: str) -> tuple[str, dict[str, str]]:
    scheme, _, rest = value.strip().partition(" ")
    params = {k.lower(): v for k, v in re.findall(r'(\w+)\s*=\s*"?([^",]*)"?', rest)}
    return scheme.lower(), params


def digest_authorization(method: str, uri: str, user: str, password: str, params: dict[str, str]) -> str:
    realm = params.get("realm", "")
    nonce = params.get("nonce", "")
    ha1 = hashlib.md5(f"{user}:{realm}:{password}".encode()).hexdigest()
    ha2 = hashlib.md5(f"{method}:{uri}".encode()).hexdigest()
    qop = params.get("qop", "")
    if "auth" in [q.strip() for q in qop.split(",")]:
        nc = "00000001"
        cnonce = os.urandom(8).hex()
        resp = hashlib.md5(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}".encode()).hexdigest()
        return (f'Digest username="{user}", realm="{realm}", nonce="{nonce}", uri="{uri}", '
                f'response="{resp}", qop=auth, nc={nc}, cnonce="{cnonce}"')
    resp = hashlib.md5(f"{ha1}:{nonce}:{ha2}".encode()).hexdigest()
    return f'Digest username="{user}", realm="{realm}", nonce="{nonce}", uri="{uri}", response="{resp}"'


def rtsp_request(url: str, method: str = "DESCRIBE", timeout: float = 3.0, auth_timeout: float = 8.0) -> RtspResponse:
    """Send one RTSP request; on a 401 challenge, retry once with the URL's credentials.

    `timeout` covers connecting and the first reply. The reply to the request carrying credentials gets
    `auth_timeout`, because servers often pause before refusing a wrong password (MediaMTX waits 2 s) and a
    busy camera can be slower still; timing out there must not read as "the camera did not answer".
    """
    host, port, user, pw, clean = _split(url)
    if not host:
        return RtspResponse(status=None, error="PROTOCOL", reason="no host")
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except socket.timeout:
        return RtspResponse(status=None, error="TIMEOUT")
    except OSError:
        return RtspResponse(status=None, error="UNREACHABLE")
    try:
        sock.settimeout(timeout)
        cseq = 1

        def send(auth: Optional[str]) -> tuple[int, str, dict[str, str]]:
            nonlocal cseq
            lines = [f"{method} {clean} RTSP/1.0", f"CSeq: {cseq}", f"User-Agent: {USER_AGENT}"]
            if method == "DESCRIBE":
                lines.append("Accept: application/sdp")
            if auth:
                lines.append(f"Authorization: {auth}")
            sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            cseq += 1
            return _recv_response(sock)

        status, reason, headers = send(None)
        if status == 401 and user:
            scheme, params = _parse_challenge(headers.get("www-authenticate", ""))
            if scheme == "digest":
                auth = digest_authorization(method, clean, user, pw, params)
            else:
                auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()
            sock.settimeout(max(timeout, auth_timeout))
            try:
                status, reason, headers = send(auth)
            except socket.timeout:
                return RtspResponse(status=None, error="AUTH_NO_REPLY", auth_sent=True)
            return RtspResponse(status=status, reason=reason, headers=headers, auth_sent=True)
        return RtspResponse(status=status, reason=reason, headers=headers)
    except socket.timeout:
        return RtspResponse(status=None, error="TIMEOUT")
    except (OSError, ValueError):
        return RtspResponse(status=None, error="PROTOCOL")
    finally:
        try:
            sock.close()
        except OSError:
            pass


def classify(resp: RtspResponse) -> str:
    """OK | AUTH_FAILED | AUTH_REQUIRED | AUTH_NO_REPLY | NOT_FOUND | UNREACHABLE | TIMEOUT | PROTOCOL | OTHER"""
    if resp.status is None:
        return resp.error or "PROTOCOL"
    if 200 <= resp.status < 300:
        return "OK"
    if resp.status in (401, 403):
        return "AUTH_FAILED" if resp.auth_sent else "AUTH_REQUIRED"
    if resp.status in (404, 454):
        return "NOT_FOUND"
    return "OTHER"
