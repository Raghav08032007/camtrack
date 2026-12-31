"""Confirming an email address and resetting a password, with real emails to a test mail server."""

import re
import sys
import time
from datetime import timedelta
from pathlib import Path

import pyotp
import pytest

from backend.app import account_email
from backend.app.extensions import db
from backend.app.models import AccountCode, AuditLog, User, utcnow

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import account as account_script  # noqa: E402
from fake_smtp import FakeMail  # noqa: E402

OLD, NEW = "Old-password-1", "New-password-2"


@pytest.fixture()
def mail(app):
    server = FakeMail()
    app.config.update(server.settings, PUBLIC_APP_URL="https://shop.example")
    account_email._signups.clear()
    yield server
    server.close()


def sign_up(client, email="owner@example.com", **more):
    return client.post("/api/auth/register", json={"organization_name": "Shop", "name": "Owner", "email": email, "password": OLD, **more})


def hdr(res):
    return {"Authorization": f"Bearer {res.json['access_token']}"}


def login(client, password, email="owner@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def newest(mail, n=1, timeout=8):
    """The newest email once there are n; reset emails go out in the background."""
    end = time.time() + timeout
    while len(mail.messages) < n and time.time() < end:
        time.sleep(0.02)
    assert len(mail.messages) == n
    return mail.messages[-1]


def code_in(msg):
    return re.search(r"\b\d{6}\b", msg.get_content()).group()


def link_in(msg):
    base, token = re.search(r"(https?://\S+)#(\S+)", msg.get_content()).groups()
    assert base == "https://shop.example/reset-password"
    return token


def older(purpose, seconds):
    """Move what was sent into the past, instead of waiting."""
    for row in AccountCode.query.filter_by(purpose=purpose):
        row.created_at -= timedelta(seconds=seconds)
        row.expires_at -= timedelta(seconds=seconds)
    db.session.commit()


def confirm(client, headers, code):
    return client.post("/api/auth/confirm-email", headers=headers, json={"code": code})


def reset(client, token, password=NEW, **kw):
    return client.post("/api/auth/reset-password", json={"token": token, "password": password}, **kw)


# -- confirming ------------------------------------------------------------------------------------------------------
def test_a_new_owner_reaches_nothing_until_the_code_is_typed(client, mail):
    res = sign_up(client)
    assert res.status_code == 201 and res.json["confirm_email"] and res.json["email_sent"]
    msg, h = newest(mail), hdr(res)
    assert msg.rcpt == ["owner@example.com"] and msg["Date"] and msg["Message-ID"].endswith("@camtrack.example>")
    for method, path in (("get", "/api/sites"), ("post", "/api/sites"), ("get", "/api/cameras"), ("get", "/api/privacy/export")):
        got = getattr(client, method)(path, headers=h, **({"json": {"name": "X"}} if method == "post" else {}))
        assert (got.status_code, got.json["reason_code"]) == (403, "EMAIL_NOT_CONFIRMED"), path
    assert client.get("/api/auth/me", headers=h).json["confirm_email"] is True
    assert login(client, OLD).json["confirm_email"] is True
    code = code_in(msg)
    assert confirm(client, h, f" {code[:3]} {code[3:]} ").json == {"confirmed": True}  # typed the way people type codes
    assert client.get("/api/sites", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).json["confirm_email"] is False


def test_five_wrong_codes_end_a_code_even_for_the_right_one(client, mail):
    h = hdr(sign_up(client))
    code = code_in(newest(mail))
    wrong = f"{(int(code) + 1) % 10 ** 6:06d}"
    assert [confirm(client, h, wrong).json["reason_code"] for _ in range(6)] == ["CODE_WRONG"] * 5 + ["CODE_TOO_MANY"]
    assert confirm(client, h, code).json["reason_code"] == "CODE_TOO_MANY"
    older("confirm", 61)
    assert client.post("/api/auth/confirm-email/send", headers=h, json={}).json["sent"]
    assert confirm(client, h, code_in(newest(mail, 2))).status_code == 200


def test_a_code_ends_after_30_minutes_and_belongs_to_one_account(client, mail):
    a, b = hdr(sign_up(client, "a@example.com")), hdr(sign_up(client, "b@example.com"))
    code_a = code_in(mail.messages[0])
    if code_a != code_in(mail.messages[1]):
        assert confirm(client, b, code_a).json["reason_code"] == "CODE_WRONG"
    older("confirm", 30 * 60 + 1)
    assert confirm(client, a, code_a).json["reason_code"] == "CODE_EXPIRED"


def test_a_typing_mistake_in_the_address_can_be_corrected(client, mail):
    sign_up(client, "taken@example.com")
    h = hdr(sign_up(client, "onwer@example.com"))
    first = code_in(newest(mail, 2))
    older("confirm", 61)

    def send(email):
        return client.post("/api/auth/confirm-email/send", headers=h, json={"email": email})

    assert send("taken@example.com").status_code == 409
    assert send("a@example.com, b@example.com").json["reason_code"] == "EMAIL_INVALID"
    assert send("owner@example.com").json == {"sent": True, "email": "owner@example.com"}
    msg = newest(mail, 3)
    assert msg.rcpt == ["owner@example.com"]
    if first != code_in(msg):
        assert confirm(client, h, first).status_code == 400  # the code of the wrong address
    assert confirm(client, h, code_in(msg)).status_code == 200
    assert login(client, OLD).status_code == 200
    assert "confirmed" in send("other@example.com").json  # a confirmed address cannot be changed this way
    assert User.query.filter_by(email="other@example.com").first() is None


def test_emails_to_one_account_are_limited(client, mail):
    h = hdr(sign_up(client))
    send = lambda: client.post("/api/auth/confirm-email/send", headers=h, json={"email": "new@example.com"})  # noqa: E731
    res = send()
    assert (res.status_code, res.json["reason_code"]) == (429, "WAIT") and 0 < res.json["wait_seconds"] <= 61
    assert User.query.one().email == "owner@example.com"  # refused, so nothing changed
    for _ in range(4):
        older("confirm", 61)
        assert send().status_code == 200
    older("confirm", 61)
    assert send().json["wait_seconds"] > 600
    older("confirm", 3600)
    assert send().status_code == 200


def test_an_email_that_cannot_be_sent_is_said_and_can_be_retried(client, mail):
    mail.refuse = True
    res = sign_up(client)
    assert res.status_code == 201 and res.json["confirm_email"] and not res.json["email_sent"]
    assert client.post("/api/auth/confirm-email/send", headers=hdr(res), json={}).json["reason_code"] == "EMAIL_NOT_SENT"
    mail.refuse = False
    assert client.post("/api/auth/confirm-email/send", headers=hdr(res), json={}).json["sent"]  # at once, no waiting


def test_one_visitor_can_send_only_a_few_sign_up_emails(app, client, mail):
    app.config["SIGNUPS_PER_HOUR"] = 2
    assert [sign_up(client, f"x{n}@example.com").status_code for n in range(4)] == [201, 201, 429, 429]
    assert User.query.count() == 2
    assert sign_up(client, "y@example.com", organization_name="").status_code == 400


def test_team_logins_and_servers_without_email_are_not_asked(app, client, mail):
    h = hdr(sign_up(client))
    confirm(client, h, code_in(newest(mail)))
    client.post("/api/users/invite", headers=h, json={"name": "M", "email": "m@example.com", "password": OLD, "role": "manager"})
    member = login(client, OLD, "m@example.com")
    assert member.json["confirm_email"] is False and client.get("/api/sites", headers=hdr(member)).status_code == 200
    for missing in ("SMTP_HOST", "SMTP_FROM", "PUBLIC_APP_URL"):
        kept, app.config[missing] = app.config[missing], ""
        res = sign_up(client, f"{missing.lower()}@example.com")
        assert not res.json["confirm_email"] and client.get("/api/sites", headers=hdr(res)).status_code == 200
        assert client.get("/api/auth/options").json == {"email": False}
        assert client.post("/api/auth/forgot-password", json={"email": "owner@example.com"}).status_code == 409
        app.config[missing] = kept
    assert client.get("/api/auth/options").json == {"email": True} and len(mail.messages) == 1


@pytest.mark.parametrize("bad", ["a@x.com, b@y.com", "a@x.com\r\nBcc: b@y.com", "a@x", "a b@x.com", "<a@x.com>", "a@x..com", "@x.com", "ஆ@x.com",
                                 "a@x.com\n", "x" * 170 + "@example.com"])
def test_only_one_plain_address_is_accepted(client, mail, bad):
    ok = bad.strip() == "a@x.com"  # spaces and line breaks around an address are dropped
    assert sign_up(client, bad).status_code == (201 if ok else 400)
    assert len(mail.messages) == (1 if ok else 0)
    assert client.post("/api/auth/forgot-password", json={"email": bad}).status_code == (200 if ok else 400)


# -- forgotten password ----------------------------------------------------------------------------------------------
@pytest.fixture()
def owner(client, mail):
    res = sign_up(client)
    confirm(client, hdr(res), code_in(newest(mail)))
    mail.messages.clear()
    return res


def forgot(client, email="owner@example.com", **kw):
    return client.post("/api/auth/forgot-password", json={"email": email}, **kw)


def test_a_new_password_ends_every_old_sign_in(client, mail, owner):
    other = login(client, OLD)
    assert forgot(client).json == {"sent": True}
    token = link_in(newest(mail))
    assert reset(client, token).json == {"changed": True}
    for old in (owner, other):
        res = client.get("/api/sites", headers=hdr(old))
        assert (res.status_code, res.json["reason_code"]) == (401, "SESSION_ENDED")
        res = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {old.json['refresh_token']}"})
        assert (res.status_code, res.json["reason_code"]) == (401, "SESSION_ENDED")
    assert login(client, OLD).status_code == 401
    # the browser still sends its old token while signing in again
    fresh = client.post("/api/auth/login", headers=hdr(owner), json={"email": "owner@example.com", "password": NEW})
    assert client.get("/api/sites", headers=hdr(fresh)).status_code == 200
    renewed = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {fresh.json['refresh_token']}"})
    assert client.get("/api/sites", headers=hdr(renewed)).status_code == 200
    told = newest(mail, 2)
    assert "was changed" in told.get_content() and NEW not in told.get_content()
    assert {"PASSWORD_RESET", "EMAIL_CONFIRMED"} <= {a.action for a in AuditLog.query}


def test_a_link_works_once_for_30_minutes_and_ends_the_others(client, mail, owner):
    forgot(client)
    first = link_in(newest(mail))
    older("reset", 61)
    forgot(client)
    second = link_in(newest(mail, 2))
    assert reset(client, first, "short").json["reason_code"] == "PASSWORD_INVALID"  # does not use the link up
    assert reset(client, first).status_code == 200
    for token in (first, second, "", "x"):
        assert reset(client, token, "Another-3").json["reason_code"] == "LINK_EXPIRED"
    newest(mail, 3)
    older("reset", 61)
    forgot(client)
    late = link_in(newest(mail, 4))
    older("reset", 30 * 60)
    assert reset(client, late, "Another-3").json["reason_code"] == "LINK_EXPIRED"
    assert login(client, NEW).status_code == 200


def test_nothing_says_whether_an_address_has_an_account(client, mail, owner):
    known, unknown = forgot(client), forgot(client, "nobody@example.com")
    assert (known.status_code, known.data) == (unknown.status_code, unknown.data)
    again = forgot(client)  # too soon for another email: the same answer too
    assert (again.status_code, again.data) == (known.status_code, known.data)
    newest(mail)
    time.sleep(0.3)
    assert [m.rcpt for m in mail.messages] == [["owner@example.com"]]


def test_the_link_never_follows_a_forged_address_of_the_server(client, mail, owner):
    forgot(client, headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example", "Origin": "https://evil.example"})
    assert "evil" not in newest(mail).as_string()


def test_resetting_lifts_the_lock_but_keeps_two_step_sign_in(client, mail, owner):
    secret = client.post("/api/auth/mfa/setup", headers=hdr(owner)).json["secret"]
    now = time.time()
    client.post("/api/auth/mfa/enable", headers=hdr(owner), json={"otp_code": pyotp.TOTP(secret).at(now)})
    pending = login(client, OLD).json["mfa_token"]
    for _ in range(11):
        last = login(client, "wrong-password")
    assert last.status_code == 429
    forgot(client)
    reset(client, link_in(newest(mail)))
    code = pyotp.TOTP(secret).at(now + 30)
    # someone who knew the old password and stood at the second step is out too
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": pending, "otp_code": code}).json["reason_code"] == "MFA_TOKEN_INVALID"
    res = login(client, NEW)
    assert res.status_code == 200 and res.json["mfa_required"] and "access_token" not in res.json
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": res.json["mfa_token"], "otp_code": code}).status_code == 200


def test_someone_can_take_back_an_address_another_person_signed_up_with(client, mail):
    squatter = sign_up(client)
    newest(mail)
    forgot(client)
    reset(client, link_in(newest(mail, 2)))
    assert client.get("/api/auth/me", headers=hdr(squatter)).status_code == 401
    assert login(client, NEW).json["confirm_email"] is False  # the link proved the mailbox


def test_a_link_for_an_address_that_has_changed_is_refused(client, mail):
    h = hdr(sign_up(client, "wrong@example.com"))
    forgot(client, "wrong@example.com")
    token = link_in(newest(mail, 2))
    older("confirm", 61)
    client.post("/api/auth/confirm-email/send", headers=h, json={"email": "right@example.com"})
    assert reset(client, token).json["reason_code"] == "LINK_EXPIRED"


def test_codes_and_links_are_not_readable_in_the_database_or_the_export(client, mail, owner):
    forgot(client)
    token = link_in(newest(mail))
    rows = [str(tuple(r)) for r in db.session.execute(db.select(AccountCode.__table__))]
    assert rows and not any(token in r for r in rows)
    export = client.get("/api/privacy/export", headers=hdr(owner)).data.decode()
    assert token not in export and "code_hash" not in export


def test_emails_follow_the_chosen_language(client, mail):
    for lang, word in (("ta", "குறியீடு"), ("hi", "कोड"), ("xx", "Your code")):
        mail.messages.clear()
        sign_up(client, f"{lang}@example.com", lang=lang)
        assert word in newest(mail).get_content()
    assert {k: set(v) for k, v in account_email.TEXTS.items()} == {k: {"confirm", "reset", "changed"} for k in ("en", "ta", "hi")}


# -- for whoever runs the server --------------------------------------------------------------------------------------
def test_reset_link_made_on_a_server_without_email(app, client, capsys):
    sign_up(client)
    assert account_script.main(["reset-link", "nobody@example.com"], app) == 1
    assert account_script.main(["reset-link", "OWNER@example.com"], app) == 0
    base, token = capsys.readouterr().out.strip().splitlines()[-1].split("#")
    assert base == "http://127.0.0.1:5050/reset-password"
    assert reset(client, token).status_code == 200 and login(client, NEW).status_code == 200
    user = User.query.one()
    assert user.email_confirmed_at is None  # handed over by a person: it says nothing about the mailbox
    assert AuditLog.query.filter_by(action="RESET_LINK_MADE").count() == 1
    assert AccountCode.query.one().created_at <= utcnow()


def test_the_test_email_says_what_is_wrong(app, mail, capsys):
    assert account_script.main(["test-email", "me@example.com"], app) == 0
    assert newest(mail).rcpt == ["me@example.com"]
    mail.refuse = True
    assert account_script.main(["test-email", "me@example.com"], app) == 1
    assert "NOT SENT: The mail server refused" in capsys.readouterr().out
