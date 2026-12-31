"""Emails about the account itself: confirming a new owner's address, and resetting a forgotten password.

Both are on only when the server can send email and knows its own web address (``email_on``). Without that, sign-up works
as before and whoever runs the server makes a reset link with ``scripts/account.py reset-link EMAIL``.

- A new owner types a 6-digit code from the email. Until then their login reaches nothing but this step
  (roles.guard_request). Team logins are made by an owner who is already confirmed, so they are not asked.
- A forgotten password: the answer never says whether the address has an account. The link works once, for 30 minutes, and
  is built from PUBLIC_APP_URL, never from the request, so nobody can make CamTrack send a link to their own site.
- A new password ends every sign-in made with the old one (``User.session_version``), and does not turn off two-step sign-in.
- Codes and links are stored only as keyed hashes. A wrong code counts at once, and five wrong ones end it.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Optional

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from werkzeug.security import generate_password_hash

from backend.app.channels import Message, SendResult, send_email
from backend.app.extensions import db
from backend.app.models import AccountCode, AuditLog, User, utcnow

account_bp = Blueprint("account", __name__, url_prefix="/api/auth")
logger = logging.getLogger("camtrack.account_email")

VALID_FOR = timedelta(minutes=30)
MAX_TRIES = 5
WAIT_S = 60  # between two emails of one kind to one account
MAX_PER_HOUR = 5
PASSWORD_MIN, PASSWORD_MAX = 6, 200
# One plain address. Commas, spaces, line breaks and quotes could add recipients or headers to an email.
_ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9-]{2,63}")
_mailer = ThreadPoolExecutor(max_workers=3, thread_name_prefix="account-mail")

# Tamil and Hindi were machine-written and NEED NATIVE-SPEAKER REVIEW before launch, like the rest of the app.
TEXTS = {
    "en": {
        "confirm": ("Your CamTrack code", "Your code is {code}\n\nType it in CamTrack to confirm this email address. It works for 30 minutes.\n\n"
                    "If you did not sign up for CamTrack, ignore this email."),
        "reset": ("Choose a new CamTrack password", "Open this link to choose a new password:\n\n{link}\n\nIt works once, for 30 minutes.\n\n"
                  "If you did not ask for this, ignore this email. Your password stays the same."),
        "changed": ("Your CamTrack password was changed", "The password for {email} was changed, and every device was signed out.\n\n"
                    "If this was not you, choose a new password now: {link}"),
    },
    "ta": {
        "confirm": ("உங்கள் CamTrack குறியீடு", "உங்கள் குறியீடு {code}\n\nஇந்த மின்னஞ்சல் முகவரியை உறுதிப்படுத்த இதை CamTrack-இல் உள்ளிடவும். இது 30 நிமிடங்கள் செல்லும்.\n\n"
                    "நீங்கள் CamTrack-இல் பதிவு செய்யவில்லை என்றால், இந்த மின்னஞ்சலைப் புறக்கணிக்கவும்."),
        "reset": ("புதிய CamTrack கடவுச்சொல்லைத் தேர்ந்தெடுங்கள்", "புதிய கடவுச்சொல்லைத் தேர்ந்தெடுக்க இந்த இணைப்பைத் திறக்கவும்:\n\n{link}\n\nஇது ஒரு முறை மட்டும், 30 நிமிடங்களுக்குள் வேலை செய்யும்.\n\n"
                  "நீங்கள் இதைக் கேட்கவில்லை என்றால், இந்த மின்னஞ்சலைப் புறக்கணிக்கவும். உங்கள் கடவுச்சொல் மாறாது."),
        "changed": ("உங்கள் CamTrack கடவுச்சொல் மாற்றப்பட்டது", "{email} கணக்கின் கடவுச்சொல் மாற்றப்பட்டது; எல்லா சாதனங்களும் வெளியேற்றப்பட்டன.\n\n"
                    "இதைச் செய்தது நீங்கள் இல்லை என்றால், இப்போதே புதிய கடவுச்சொல்லைத் தேர்ந்தெடுங்கள்: {link}"),
    },
    "hi": {
        "confirm": ("आपका CamTrack कोड", "आपका कोड {code} है\n\nइस ईमेल पते की पुष्टि के लिए इसे CamTrack में डालें। यह 30 मिनट तक चलेगा।\n\n"
                    "अगर आपने CamTrack पर खाता नहीं बनाया, तो इस ईमेल को अनदेखा करें।"),
        "reset": ("नया CamTrack पासवर्ड चुनें", "नया पासवर्ड चुनने के लिए यह लिंक खोलें:\n\n{link}\n\nयह एक ही बार, 30 मिनट के अंदर काम करेगा।\n\n"
                  "अगर आपने यह नहीं माँगा, तो इस ईमेल को अनदेखा करें। आपका पासवर्ड वही रहेगा।"),
        "changed": ("आपका CamTrack पासवर्ड बदल गया", "{email} का पासवर्ड बदल दिया गया है और सभी डिवाइस लॉग आउट कर दिए गए हैं।\n\n"
                    "अगर यह आपने नहीं किया, तो अभी नया पासवर्ड चुनें: {link}"),
    },
}


def email_on(config: Any) -> bool:
    return bool(config.get("SMTP_HOST") and config.get("SMTP_FROM") and config.get("PUBLIC_APP_URL"))


def address_problem(email: str) -> Optional[str]:
    if len(email) <= 180 and _ADDRESS.fullmatch(email) and ".." not in email:
        return None
    return "Type one email address, like name@example.com."


def password_problem(password: Any) -> Optional[str]:
    if isinstance(password, str) and PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        return None
    return f"The password needs {PASSWORD_MIN} to {PASSWORD_MAX} characters."


def must_confirm(user: Optional[User]) -> bool:
    return bool(user and user.role == "owner" and user.email_confirmed_at is None and email_on(current_app.config))


# -- codes and links ---------------------------------------------------------------------------------------------
def _hash(purpose: str, user_id: int, secret: str) -> str:
    text = f"account:{purpose}:{user_id if purpose == 'confirm' else ''}:{secret}"  # a 6-digit code is only unique per person
    return hmac.new(current_app.config["JWT_SECRET_KEY"].encode(), text.encode(), hashlib.sha256).hexdigest()


def _wait_for(user: User, purpose: str) -> int:
    """Seconds until this account may get another email of this kind, or 0."""
    now = utcnow()
    sent = [r.created_at for r in AccountCode.query.filter(
        AccountCode.user_id == user.id, AccountCode.purpose == purpose, AccountCode.created_at > now - timedelta(hours=1)
    ).order_by(AccountCode.id.desc())]
    if len(sent) >= MAX_PER_HOUR:
        return int((sent[MAX_PER_HOUR - 1] + timedelta(hours=1) - now).total_seconds()) + 1
    return max(0, int(WAIT_S - (now - sent[0]).total_seconds()) + 1) if sent else 0


def new_secret(user: User, purpose: str, email: str) -> tuple[AccountCode, str]:
    """A stored code or link secret. ``email`` is the address it goes to; empty when it is handed over another way."""
    AccountCode.query.filter(AccountCode.user_id == user.id, AccountCode.created_at < utcnow() - timedelta(days=1)).delete()
    secret = f"{secrets.randbelow(10 ** 6):06d}" if purpose == "confirm" else secrets.token_urlsafe(32)
    row = AccountCode(organization_id=user.organization_id, user_id=user.id, purpose=purpose, email=email,
                      code_hash=_hash(purpose, user.id, secret), expires_at=utcnow() + VALID_FOR)
    db.session.add(row)
    db.session.commit()
    return row, secret


def reset_link(secret: str) -> str:
    # After the #, so it never reaches server logs, the browser's page cache or another site
    base = (current_app.config.get("PUBLIC_APP_URL") or "http://127.0.0.1:5050").rstrip("/")
    return f"{base}/reset-password#{secret}"


# -- sending -----------------------------------------------------------------------------------------------------
def _message(kind: str, lang: Any, **values: str) -> Message:
    title, body = TEXTS.get(str(lang), TEXTS["en"])[kind]
    return Message(title=title, body=body.format(**values))


def _send(email: str, msg: Message) -> SendResult:
    from backend.app.alerts import _smtp_config

    result = send_email(_smtp_config(), [email], msg, timeout=10.0)
    if not result.ok:
        logger.error("Account email not sent: %s", result.error)
    return result


def _send_later(email: str, msg: Message) -> Future:
    """In the background, so that how long the answer takes does not say whether an account exists."""
    app = current_app._get_current_object()

    def run() -> None:
        with app.app_context():
            for pause in (5, 30, 0):
                result = _send(email, msg)
                if result.ok or not result.retryable or not pause:
                    return
                time.sleep(pause)

    return _mailer.submit(run)


def send_confirm_code(user: User, lang: Any) -> tuple[bool, int]:
    """(sent, seconds to wait). Waits for the mail server, so the person sees at once when the email did not go out."""
    wait = _wait_for(user, "confirm")
    if wait:
        return False, wait
    row, code = new_secret(user, "confirm", user.email)
    if _send(user.email, _message("confirm", lang, code=code)).ok:
        return True, 0
    db.session.delete(row)  # nothing went out: trying again may not have to wait
    db.session.commit()
    return False, 0


_signups: dict[str, list[float]] = {}  # by visitor address; the server runs one process (DECISIONS.md section 11)
_signups_lock = threading.Lock()


def too_many_signups() -> bool:
    """Each sign-up sends an email to an address someone typed, so one visitor gets only a few an hour."""
    if not email_on(current_app.config):
        return False
    who, now = request.remote_addr or "unknown", time.monotonic()
    with _signups_lock:
        for key in [k for k, times in _signups.items() if now - times[-1] > 3600]:
            del _signups[key]
        recent = [t for t in _signups.get(who, []) if now - t < 3600]
        if len(recent) >= int(current_app.config.get("SIGNUPS_PER_HOUR", 10)):
            return True
        _signups[who] = [*recent, now]
        return False


# -- endpoints ---------------------------------------------------------------------------------------------------
def _audit(user: User, action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=user.organization_id, user_id=user.id, action=action, detail=detail))


def _error(status: int, reason: str, text: str, **more: Any):
    return jsonify({"error": text, "reason_code": reason, **more}), status


@account_bp.get("/options")
def options():
    """What the sign-in pages need to know before anyone signs in."""
    return jsonify({"email": email_on(current_app.config)})


@account_bp.post("/confirm-email")
@jwt_required()
def confirm_email():
    user = db.session.get(User, int(get_jwt_identity()))
    if user is None:
        return _error(404, "NO_ACCOUNT", "Account not found")
    if user.email_confirmed_at is not None:
        return jsonify({"confirmed": True})
    code = re.sub(r"\s", "", str((request.get_json(silent=True) or {}).get("code") or ""))
    row = AccountCode.query.filter_by(user_id=user.id, purpose="confirm", email=user.email).order_by(AccountCode.id.desc()).first()
    if row is None or row.used_at is not None or row.expires_at <= utcnow():
        return _error(400, "CODE_EXPIRED", "This code no longer works. Ask for a new one.")
    # Counted in the database before looking at the code, so that many guesses at the same moment still count
    counted = AccountCode.query.filter(AccountCode.id == row.id, AccountCode.tries < MAX_TRIES, AccountCode.used_at.is_(None)).update(
        {AccountCode.tries: AccountCode.tries + 1}, synchronize_session=False)
    db.session.commit()
    if not counted:
        return _error(429, "CODE_TOO_MANY", "Too many wrong codes. Ask for a new one.")
    if not hmac.compare_digest(row.code_hash, _hash("confirm", user.id, code)):
        return _error(400, "CODE_WRONG", "That is not the code in the newest email. Check it and try again.")
    row.used_at = user.email_confirmed_at = utcnow()
    _audit(user, "EMAIL_CONFIRMED", f"{user.email} confirmed")
    db.session.commit()
    return jsonify({"confirmed": True})


@account_bp.post("/confirm-email/send")
@jwt_required()
def send_confirm_email():
    """The code again; with ``email``, to a corrected address (only while the address is not confirmed)."""
    user = db.session.get(User, int(get_jwt_identity()))
    if user is None:
        return _error(404, "NO_ACCOUNT", "Account not found")
    if not must_confirm(user):
        return jsonify({"confirmed": True})
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email") or user.email).strip().lower()
    problem = address_problem(email)
    if problem:
        return _error(400, "EMAIL_INVALID", problem)
    if email != user.email:
        if User.query.filter_by(email=email).first():
            return _error(409, "EMAIL_TAKEN", "Email already registered")
        wait = _wait_for(user, "confirm")  # before changing anything, so the address and its code always go together
        if wait:
            return _error(429, "WAIT", f"Wait {_words(wait)} before asking for another email.", wait_seconds=wait)
        _audit(user, "EMAIL_CORRECTED", f"{user.email} changed to {email} before it was confirmed")
        user.email = email
        db.session.commit()
    sent, wait = send_confirm_code(user, payload.get("lang"))
    if wait:
        return _error(429, "WAIT", f"Wait {_words(wait)} before asking for another email.", wait_seconds=wait)
    if not sent:
        return _error(502, "EMAIL_NOT_SENT", "The email could not be sent. Check the address, or try again in a few minutes.")
    return jsonify({"sent": True, "email": user.email})


def _words(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 100 else f"{seconds // 60 + 1} minutes"


@account_bp.post("/forgot-password")
def forgot_password():
    if not email_on(current_app.config):
        return _error(409, "EMAIL_NOT_SET_UP", "This CamTrack server cannot send email. Ask the person who runs it for a reset link.")
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email") or "").strip().lower()
    problem = address_problem(email)
    if problem:
        return _error(400, "EMAIL_INVALID", problem)
    user = User.query.filter_by(email=email).first()
    if user is not None and not _wait_for(user, "reset"):
        _row, secret = new_secret(user, "reset", user.email)
        _send_later(user.email, _message("reset", payload.get("lang"), link=reset_link(secret)))
    return jsonify({"sent": True})  # the same answer for an address without an account


@account_bp.post("/reset-password")
def reset_password():
    payload = request.get_json(silent=True) or {}
    problem = password_problem(payload.get("password"))
    if problem:
        return _error(400, "PASSWORD_INVALID", problem)
    now = utcnow()
    row = AccountCode.query.filter_by(purpose="reset", code_hash=_hash("reset", 0, str(payload.get("token") or ""))).first()
    user = db.session.get(User, row.user_id) if row else None
    if user is None or row.email not in ("", user.email) or not AccountCode.query.filter(
            AccountCode.id == row.id, AccountCode.used_at.is_(None), AccountCode.expires_at > now).update(
            {AccountCode.used_at: now}, synchronize_session=False):
        db.session.rollback()
        return _error(400, "LINK_EXPIRED", "This link no longer works. It can be used once, for 30 minutes. Ask for a new one.")
    AccountCode.query.filter(AccountCode.user_id == user.id, AccountCode.purpose == "reset", AccountCode.used_at.is_(None)).update(
        {AccountCode.used_at: now}, synchronize_session=False)
    user.password_hash = generate_password_hash(payload["password"])
    user.session_version = User.session_version + 1
    if row.email and user.email_confirmed_at is None:
        user.email_confirmed_at = now  # the link reached this mailbox
    _audit(user, "PASSWORD_RESET", f"{user.email} chose a new password; every device was signed out")
    db.session.commit()
    from backend.app.auth_routes import forget_fails

    forget_fails(user.email)
    if email_on(current_app.config):
        base = current_app.config["PUBLIC_APP_URL"].rstrip("/")
        _send_later(user.email, _message("changed", payload.get("lang"), email=user.email, link=f"{base}/forgot-password"))
    return jsonify({"changed": True})
