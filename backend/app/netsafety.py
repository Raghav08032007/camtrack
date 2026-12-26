"""Phase 12: where the server may open a camera address (SSRF protection).

The server itself opens camera addresses when it tests a camera, takes a snapshot or reads live video without a
shop PC. A camera address typed in the app must never make the server reach itself, the cloud provider's metadata
service or other machines it should not talk to.

Rules, checked when an address is saved and again just before the server opens it:

- Always refused: loopback (127.0.0.0/8, ::1) unless ``ALLOW_LOOPBACK_CAMERAS`` (tests and the local test relay
  only), link-local including cloud metadata (169.254.0.0/16, fe80::/10, fd00:ec2::254), Alibaba's metadata address
  100.100.100.200, unspecified (0.0.0.0, ::), multicast, broadcast, and the hostnames ``localhost`` and
  ``metadata.google.internal``.
- Private shop-network addresses (10/8, 172.16/12, 192.168/16, fc00::/7, 100.64/10): allowed only with
  ``ALLOW_PRIVATE_RTSP_IPS`` (on by default, because a server at the shop reads cameras on its own network; turn
  it off on a cloud server).
- Anything else must be a public address.
- A hostname is resolved and every address it resolves to must pass. For rtsp and http the server then connects to
  the address it checked, so a DNS change between the check and the connection cannot point it elsewhere. https
  keeps the name so the certificate can be checked.
- Redirects are not followed when fetching an http(s) snapshot.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Callable, Optional
from urllib.parse import urlsplit, urlunsplit

SCHEMES = {"rtsp", "rtsps", "http", "https", "usb"}
BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "metadata.google.internal", "metadata"}
METADATA_IPS = {ipaddress.ip_address("100.100.100.200"), ipaddress.ip_address("fd00:ec2::254")}
CGNAT = ipaddress.ip_network("100.64.0.0/10")

Resolver = Callable[[str], list[str]]


class UnsafeCameraAddress(ValueError):
    pass


def _resolve(host: str) -> list[str]:
    return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


def _verdict(ip_text: str, allow_private: bool, allow_loopback: bool) -> Optional[str]:
    try:
        ip = ipaddress.ip_address(ip_text.split("%", 1)[0])
    except ValueError:
        return "This is not a valid address."
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return None if allow_loopback else "A camera address cannot point at the server itself."
    if ip in METADATA_IPS or ip.is_link_local:
        return "This address belongs to the server's own network services, not a camera."
    if ip.is_unspecified or ip.is_multicast or str(ip) == "255.255.255.255":
        return "This is not a camera address."
    if ip.is_private or (ip.version == 4 and ip in CGNAT):
        return None if allow_private else "Shop-network addresses are not reachable from this server; connect the camera through a shop PC."
    if ip.is_reserved or not ip.is_global:
        return "This address is reserved and cannot be a camera."
    return None


def check_camera_url(url: str, allow_private: bool, allow_loopback: bool = False, resolve: bool = True,
                     resolver: Optional[Resolver] = None) -> str:
    """Return the URL to open (pinned to the checked address where possible), or raise UnsafeCameraAddress."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError as exc:
        raise UnsafeCameraAddress("This camera address is not valid.") from exc
    scheme = parts.scheme.lower()
    if scheme not in SCHEMES:
        raise UnsafeCameraAddress("Camera addresses start with rtsp://, rtsps://, http:// or https://.")
    if scheme == "usb":
        if not allow_private:
            raise UnsafeCameraAddress("USB cameras can only be used through a shop PC.")
        return url
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeCameraAddress("This camera address has no host.")
    if host in BLOCKED_HOSTS and not (allow_loopback and host.startswith("localhost")):
        raise UnsafeCameraAddress("A camera address cannot point at the server itself.")
    try:
        ips = [str(ipaddress.ip_address(host))]
        literal = True
    except ValueError:
        literal = False
        if not resolve:
            return url
        try:
            ips = (resolver or _resolve)(host)
        except (OSError, UnicodeError) as exc:
            raise UnsafeCameraAddress("This camera's address could not be found. Check the name or use its IP address.") from exc
        if not ips:
            raise UnsafeCameraAddress("This camera's address could not be found.")
    for ip in ips:
        reason = _verdict(ip, allow_private, allow_loopback)
        if reason:
            raise UnsafeCameraAddress(reason)
    if literal or scheme in ("https", "rtsps"):
        return url
    # pin rtsp/http to the first checked address (keeps user:password and port)
    ip = ips[0]
    netloc_host = f"[{ip}]" if ":" in ip else ip
    userinfo, _, hostport = parts.netloc.rpartition("@")
    port = f":{parts.port}" if parts.port else ""
    netloc = (f"{userinfo}@" if "@" in parts.netloc else "") + netloc_host + port
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def policy_from(config) -> dict:
    return {"allow_private": bool(config.get("ALLOW_PRIVATE_RTSP_IPS", True)),
            "allow_loopback": bool(config.get("ALLOW_LOOPBACK_CAMERAS", False))}


def install(app) -> None:
    """Make every server-side camera open (edge_core.stream) go through this check, using this app's settings."""
    from edge_core import stream

    def guard(url: str) -> str:
        return check_camera_url(url, resolve=True, **policy_from(app.config))

    stream.set_url_guard(guard)


def save_check(url: str, config) -> Optional[str]:
    """For create/update endpoints: None if the address may be saved, else a plain-language reason."""
    try:
        check_camera_url(url, resolve=False, **policy_from(config))
    except UnsafeCameraAddress as exc:
        return str(exc)
    return None
