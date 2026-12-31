"""Phase 4: send one alert message on one channel (Telegram, email, web push).

Senders never raise and never put a secret (bot token, SMTP password) in an error message. Each returns a
SendResult saying whether the channel accepted the message, and if not, whether trying again later can help.
Limits follow the Telegram Bot API docs (core.telegram.org/bots/api): photo upload 10 MB, any file as a document
50 MB, caption 1024 characters, text 4096; video other than MPEG-4 is sent as a document, so WebM clips are too.
"""

from __future__ import annotations

import json
import smtplib
import ssl
import time
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Any, Optional
from urllib import error as urlerror
from urllib import request as urlrequest

from backend.app import webpush

TELEGRAM_PHOTO_MAX = 10 * 1024 * 1024
TELEGRAM_FILE_MAX = 50 * 1024 * 1024
EMAIL_ATTACH_MAX = 15 * 1024 * 1024  # most mail servers refuse messages over 20-25 MB, and base64 adds a third


@dataclass
class Message:
    title: str
    body: str
    severity: str = "medium"
    url: Optional[str] = None
    snapshot: Optional[bytes] = None
    clip: Optional[bytes] = None
    clip_name: str = "clip.webm"
    event_id: Optional[int] = None


@dataclass
class SendResult:
    ok: bool
    ref: Optional[str] = None
    error: Optional[str] = None
    retryable: bool = False
    retry_after: Optional[float] = None
    notes: list[str] = field(default_factory=list)
    drop_subscriptions: list[str] = field(default_factory=list)


# -- Telegram ---------------------------------------------------------------------------------------------------
def _multipart(fields: dict[str, str], file_field: str, filename: str, data: bytes, mime: str) -> tuple[bytes, str]:
    boundary = f"----CamTrack{uuid.uuid4().hex}"
    out = []
    for name, value in fields.items():
        out.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    out.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
               f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def _telegram_call(base: str, token: str, method: str, body: bytes, content_type: str,
                   timeout: float) -> SendResult:
    req = urlrequest.Request(f"{base.rstrip('/')}/bot{token}/{method}", data=body,
                             headers={"Content-Type": content_type}, method="POST")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
    except urlerror.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8") or "{}")
        except (ValueError, OSError):
            payload = {}
        retry_after = (payload.get("parameters") or {}).get("retry_after")
        desc = str(payload.get("description") or f"HTTP {exc.code}")[:200]
        return SendResult(False, error=f"Telegram {exc.code}: {desc}",
                          retryable=exc.code == 429 or exc.code >= 500,
                          retry_after=float(retry_after) if isinstance(retry_after, (int, float)) else None)
    except (urlerror.URLError, TimeoutError, OSError) as exc:  # the URL holds the token: never print it
        return SendResult(False, error=f"Telegram unreachable ({type(exc).__name__})", retryable=True)
    except ValueError:
        return SendResult(False, error="Telegram sent an unreadable answer", retryable=True)
    if not payload.get("ok"):
        return SendResult(False, error=f"Telegram: {str(payload.get('description') or 'not accepted')[:200]}")
    return SendResult(True, ref=str((payload.get("result") or {}).get("message_id") or ""))


def send_telegram(base: str, token: str, chat_id: str, msg: Message, timeout: float = 15.0) -> SendResult:
    text = f"{msg.title}\n{msg.body}" + (f"\n{msg.url}" if msg.url else "")
    if msg.snapshot and len(msg.snapshot) <= TELEGRAM_PHOTO_MAX:
        body, ctype = _multipart({"chat_id": chat_id, "caption": text[:1024]}, "photo", "snapshot.jpg",
                                 msg.snapshot, "image/jpeg")
        res = _telegram_call(base, token, "sendPhoto", body, ctype, timeout)
    else:
        res = _telegram_call(base, token, "sendMessage",
                             json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode("utf-8"),
                             "application/json", timeout)
    if res.ok and msg.clip:
        if len(msg.clip) > TELEGRAM_FILE_MAX:
            res.notes.append("clip over Telegram's 50 MB limit; open it in CamTrack")
        else:
            mime = "video/webm" if msg.clip_name.endswith(".webm") else "video/mp4"
            body, ctype = _multipart({"chat_id": chat_id, "caption": "Clip", "disable_notification": "true",
                                      "reply_to_message_id": res.ref or ""},
                                     "document", msg.clip_name, msg.clip, mime)
            clip_res = _telegram_call(base, token, "sendDocument", body, ctype, timeout * 4)
            if not clip_res.ok:
                res.notes.append(f"clip not sent: {clip_res.error}")
    return res


# -- Email ------------------------------------------------------------------------------------------------------
def send_email(smtp: dict[str, Any], recipients: list[str], msg: Message, timeout: float = 20.0) -> SendResult:
    if not smtp.get("host") or not smtp.get("from"):
        return SendResult(False, error="Email is not set up on this server (SMTP host and sender)")
    em = EmailMessage()
    em["Subject"] = msg.title[:200]
    em["From"] = smtp["from"]
    em["To"] = ", ".join(recipients)
    # Mail servers mark email without these as spam. The id is made from the sender's domain, not this computer's name.
    em["Date"] = formatdate()
    em["Message-ID"] = make_msgid(domain=parseaddr(smtp["from"])[1].rpartition("@")[2] or "camtrack.invalid")
    em["Auto-Submitted"] = "auto-generated"
    em.set_content(msg.body + (f"\n\nOpen in CamTrack: {msg.url}" if msg.url else ""))
    notes: list[str] = []
    if msg.snapshot:
        em.add_attachment(msg.snapshot, maintype="image", subtype="jpeg", filename="snapshot.jpg")
    if msg.clip:
        if len(msg.clip) <= EMAIL_ATTACH_MAX:
            em.add_attachment(msg.clip, maintype="video", subtype="webm" if msg.clip_name.endswith(".webm") else "mp4",
                              filename=msg.clip_name)
        else:
            notes.append("clip too large for email; open it in CamTrack")
    security = str(smtp.get("security") or "starttls").lower()
    try:
        if security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(smtp["host"], int(smtp.get("port") or 465), timeout=timeout,
                                                    context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(smtp["host"], int(smtp.get("port") or 587), timeout=timeout)
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if smtp.get("username"):
                server.login(smtp["username"], smtp.get("password") or "")
            refused = server.send_message(em)
    except smtplib.SMTPAuthenticationError:
        return SendResult(False, error="The mail server refused the CamTrack sender's login")
    except smtplib.SMTPRecipientsRefused:
        return SendResult(False, error="The mail server refused every recipient address")
    except (smtplib.SMTPException, OSError) as exc:
        return SendResult(False, error=f"Mail server unreachable or busy ({type(exc).__name__})", retryable=True)
    if refused:
        notes.append(f"refused for {len(refused)} recipient(s)")
    return SendResult(True, ref=em.get("Message-ID"), notes=notes)


# -- Web push ---------------------------------------------------------------------------------------------------
def send_web_push(vapid_private: str, subject: str, subscriptions: list[dict[str, Any]], msg: Message,
                  timeout: float = 10.0) -> SendResult:
    if not vapid_private or not subject:
        return SendResult(False, error="Web push is not set up on this server (VAPID key and contact)")
    payload = json.dumps({"title": msg.title, "body": msg.body[:500], "url": msg.url, "event_id": msg.event_id,
                          "severity": msg.severity}).encode("utf-8")
    accepted, errors, drop, retryable = 0, [], [], False
    for sub in subscriptions:
        endpoint = str(sub.get("endpoint") or "")
        keys = sub.get("keys") or {}
        try:
            body = webpush.encrypt(payload, keys["p256dh"], keys["auth"])
            req = urlrequest.Request(endpoint, data=body, method="POST", headers={
                "Authorization": webpush.vapid_header(endpoint, vapid_private, subject),
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400",
                "Urgency": "high" if msg.severity in ("high", "critical") else "normal"})
            with urlrequest.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    accepted += 1
        except urlerror.HTTPError as exc:
            if exc.code in (404, 410):  # the browser unsubscribed or the subscription expired
                drop.append(endpoint)
            else:
                retryable = retryable or exc.code == 429 or exc.code >= 500
                errors.append(f"push service {exc.code}")
        except (KeyError, ValueError) as exc:
            errors.append(f"bad subscription ({type(exc).__name__})")
        except (urlerror.URLError, TimeoutError, OSError) as exc:
            retryable = True
            errors.append(f"push service unreachable ({type(exc).__name__})")
    if accepted:
        return SendResult(True, ref=f"{accepted} browser(s)", notes=errors, drop_subscriptions=drop)
    return SendResult(False, error="; ".join(errors)[:250] or "no browser subscribed", retryable=retryable,
                      drop_subscriptions=drop)


def monotonic_ms(start: float) -> float:
    # perf_counter, not monotonic: on Windows time.monotonic() ticks every ~15.6 ms, so fast sends read as 0 ms.
    return round((time.perf_counter() - start) * 1000, 1)
