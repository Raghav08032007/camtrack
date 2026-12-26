"""Phase 11: signed webhooks. Each stored camera event is sent to the shop's webhook addresses.

Signature (like Stripe's): header ``X-CamTrack-Signature: t=<unix seconds>,v1=<hex>`` where
``v1 = HMAC-SHA256(secret, f"{t}.{raw body}")``. Receivers should recompute it, compare in constant time and reject
messages older than 5 minutes (replay). ``verify_signature`` below is the reference check.

Safety: an address must be https and resolve only to public IP addresses (no localhost, private, link-local or
reserved ranges), checked when it is saved and again before every send; the connection goes to the IP that was
checked (so a DNS change between check and send cannot point it inside the network) and redirects are not followed.
``WEBHOOK_ALLOW_PRIVATE`` (tests and local development only) lifts the address check and allows http.

Delivery: queued in the same transaction as the event, sent by the background worker, retried after 1 min, 5 min,
30 min, 2 h and 6 h, then marked failed. Every attempt's status code or error is kept.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import secrets
import socket
import ssl
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from flask import current_app

from backend.app.extensions import db
from backend.app.models import Event, WebhookDelivery, WebhookEndpoint, utcnow
from edge_core.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

RETRY_DELAYS_S = [60, 300, 1800, 7200, 21600]  # after attempts 1..5; attempt 6 failing marks it failed
TIMEOUT_S = 5.0
MAX_TOLERANCE_S = 300
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
USER_AGENT = "CamTrack-Webhooks/1"


class UnsafeAddress(ValueError):
    pass


# --- signing -------------------------------------------------------------------------------------------------

def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign(secret: str, body: bytes, ts: Optional[int] = None) -> str:
    ts = int(time.time()) if ts is None else int(ts)
    mac = hmac.new(secret.encode("utf-8"), f"{ts}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(secret: str, body: bytes, header: str, now: Optional[int] = None,
                     tolerance_s: int = MAX_TOLERANCE_S) -> bool:
    """Reference receiver check: right secret, unchanged body, and not older than ``tolerance_s``."""
    try:
        parts = dict(p.split("=", 1) for p in (header or "").split(","))
        ts = int(parts["t"])
        given = parts["v1"]
    except (KeyError, ValueError):
        return False
    now = int(time.time()) if now is None else int(now)
    if abs(now - ts) > tolerance_s:
        return False
    expected = sign(secret, body, ts).split("v1=", 1)[1]
    return hmac.compare_digest(expected, given)


# --- address safety --------------------------------------------------------------------------------------------

def _allow_private() -> bool:
    return bool(current_app.config.get("WEBHOOK_ALLOW_PRIVATE", False))


def _ip_is_public(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
                or ip.is_unspecified or ip in ipaddress.ip_network("100.64.0.0/10"))


def check_url(url: str, resolver: Callable[..., Any] = socket.getaddrinfo) -> tuple[str, str, int, str, str]:
    """Return (scheme, host, port, path, ip to connect to) or raise UnsafeAddress with a plain reason."""
    url = (url or "").strip()
    if len(url) > 500:
        raise UnsafeAddress("The address is too long (500 characters at most).")
    parts = urlsplit(url)
    allow_private = _allow_private()
    if parts.scheme != "https" and not (allow_private and parts.scheme == "http"):
        raise UnsafeAddress("The address must start with https://")
    if not parts.hostname:
        raise UnsafeAddress("The address has no host name.")
    if parts.username or parts.password:
        raise UnsafeAddress("Put no user name or password in the address; the signature proves it is CamTrack.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = resolver(parts.hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise UnsafeAddress("The host name could not be found.") from None
    ips = []
    for info in infos:
        try:
            ips.append(ipaddress.ip_address(info[4][0].split("%", 1)[0]))
        except ValueError:
            continue
    if not ips:
        raise UnsafeAddress("The host name could not be found.")
    if not allow_private and not all(_ip_is_public(ip) for ip in ips):
        raise UnsafeAddress("The address points inside a private network. Webhooks go only to public internet "
                            "addresses.")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return parts.scheme, parts.hostname, port, path, str(ips[0])


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to a fixed IP while the certificate is checked for the real host name."""

    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def post_json(url: str, body: bytes, headers: dict[str, str]) -> tuple[Optional[int], Optional[str]]:
    """POST once; (status code, None) on any HTTP answer, (None, reason) when it could not be sent."""
    try:
        scheme, host, port, path, ip = check_url(url)
    except UnsafeAddress as exc:
        return None, str(exc)
    conn_cls = _PinnedHTTPSConnection if scheme == "https" else _PinnedHTTPConnection
    conn = conn_cls(host, ip, port, TIMEOUT_S)
    try:
        conn.request("POST", path, body=body, headers={**headers, "Host": host if port in (80, 443) else f"{host}:{port}"})
        resp = conn.getresponse()
        resp.read(4096)  # redirects (3xx) are an answer, not followed
        return resp.status, None
    except ssl.SSLError:
        return None, "The address's HTTPS certificate was not accepted."
    except (socket.timeout, TimeoutError):
        return None, f"No answer within {TIMEOUT_S:.0f} seconds."
    except OSError as exc:
        return None, f"Could not connect ({type(exc).__name__})."
    finally:
        conn.close()


# --- endpoints, queueing and sending ---------------------------------------------------------------------------

def create_endpoint(org_id: int, user_id: Optional[int], url: str, event_types: list[str],
                    min_severity: str) -> tuple[WebhookEndpoint, str]:
    check_url(url)
    secret = new_secret()
    ep = WebhookEndpoint(organization_id=org_id, url=url.strip(),
                         secret_encrypted=encrypt_secret(secret, current_app.config["FERNET_KEY"]),
                         event_types=sorted(set(event_types)), min_severity=min_severity,
                         created_by_user_id=user_id)
    db.session.add(ep)
    return ep, secret


def _wants(ep: WebhookEndpoint, evt: Event) -> bool:
    if ep.event_types and evt.type not in ep.event_types:
        return False
    return SEVERITY_RANK.get(evt.severity, 2) >= SEVERITY_RANK.get(ep.min_severity, 1)


def enqueue(evt: Event) -> list[WebhookDelivery]:
    """Queue one delivery per matching active address. Call after the event is flushed, in its transaction."""
    rows = []
    for ep in WebhookEndpoint.query.filter_by(organization_id=evt.organization_id, active=True).all():
        if _wants(ep, evt):
            row = WebhookDelivery(organization_id=evt.organization_id, endpoint_id=ep.id, event_id=evt.id,
                                  kind="event", next_attempt_at=utcnow())
            db.session.add(row)
            rows.append(row)
    return rows


def payload_for(row: WebhookDelivery) -> dict[str, Any]:
    from backend.app.public_api import public_event

    base = {"id": f"whd_{row.id}", "created_at": row.created_at.isoformat() + "Z"}
    if row.kind == "test":
        return {**base, "type": "test", "data": {"message": "Test message from CamTrack. Your endpoint works."}}
    evt = db.session.get(Event, row.event_id) if row.event_id else None
    return {**base, "type": "event.created", "data": public_event(evt) if evt else None}


Sender = Callable[[str, bytes, dict[str, str]], tuple[Optional[int], Optional[str]]]


def attempt(row: WebhookDelivery, now: Optional[datetime] = None, sender: Optional[Sender] = None) -> WebhookDelivery:
    now = now or utcnow()
    ep = db.session.get(WebhookEndpoint, row.endpoint_id)
    if ep is None or not ep.active:
        row.status, row.last_error, row.next_attempt_at = "failed", "The webhook address was removed or paused.", None
        return row
    body = json.dumps(payload_for(row), separators=(",", ":"), sort_keys=True).encode("utf-8")
    secret = decrypt_secret(ep.secret_encrypted, current_app.config["FERNET_KEY"])
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT,
               "X-CamTrack-Signature": sign(secret, body), "X-CamTrack-Delivery": f"whd_{row.id}",
               "X-CamTrack-Event": "test" if row.kind == "test" else "event.created"}
    code, error = (sender or post_json)(ep.url, body, headers)
    row.attempts += 1
    row.last_status_code = code
    if code is not None and 200 <= code < 300:
        row.status, row.delivered_at, row.next_attempt_at, row.last_error = "delivered", now, None, None
        return row
    row.last_error = (error or f"The address answered {code}.")[:255]
    if row.attempts > len(RETRY_DELAYS_S):
        row.status, row.next_attempt_at = "failed", None
    else:
        row.next_attempt_at = now + timedelta(seconds=RETRY_DELAYS_S[row.attempts - 1])
    return row


ROUND_BUDGET_S = 15.0  # stop starting new sends after this long, so progress is saved and the round ends
_clock = time.monotonic  # replaced in tests
_worker: Optional[Any] = None
_stop: Optional[Any] = None


def dispatch_due(limit: int = 20, now: Optional[datetime] = None, sender: Optional[Sender] = None,
                 budget_s: float = ROUND_BUDGET_S) -> int:
    """Send deliveries whose time has come. Returns how many were attempted (the rest wait for the next round)."""
    now = now or utcnow()
    rows = (WebhookDelivery.query.filter(WebhookDelivery.status == "pending",
                                         WebhookDelivery.next_attempt_at <= now)
            .order_by(WebhookDelivery.next_attempt_at.asc(), WebhookDelivery.id.asc()).limit(limit).all())
    started = _clock()
    tried = 0
    for row in rows:
        if tried and _clock() - started > budget_s:
            break
        tried += 1
        try:
            attempt(row, now=now, sender=sender)
        except Exception as exc:  # one bad address never stops the others
            logger.warning("Webhook delivery %s failed: %s", row.id, type(exc).__name__)
            row.attempts += 1
            row.last_error = f"Internal error ({type(exc).__name__})."
            row.next_attempt_at = now + timedelta(seconds=RETRY_DELAYS_S[min(row.attempts, len(RETRY_DELAYS_S)) - 1])
    db.session.commit()
    return tried


def start_worker(app: Any, every_s: float = 2.0) -> None:
    """The webhook sender thread, separate from the alert sender (one per server process)."""
    global _worker, _stop
    import threading

    if _worker is not None and _worker.is_alive():
        return
    stop = _stop = threading.Event()

    def loop() -> None:
        while not stop.wait(every_s):
            try:
                with app.app_context():
                    dispatch_due()
            except Exception:
                logger.exception("Webhook worker round failed")

    _worker = threading.Thread(target=loop, name="webhook-worker", daemon=True)
    _worker.start()


def stop_worker(timeout_s: float = 5.0) -> None:
    """Stop the webhook thread after its current round (used by tests)."""
    global _worker
    if _stop is not None:
        _stop.set()
    if _worker is not None:
        _worker.join(timeout_s)
        _worker = None
