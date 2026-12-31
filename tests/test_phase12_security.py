"""Phase 12 security suite: authentication bypass, tokens, roles, tenant isolation (IDOR), injection, SSRF and
brute force. Each safeguard here was also broken on purpose once to check a test fails (PHASE12_REPORT.md)."""

from __future__ import annotations

import hashlib
import re
import socket
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pyotp
import pytest
from cryptography.fernet import Fernet
from flask_jwt_extended import create_access_token, create_refresh_token

from backend.app import create_app, roles
from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, Site, User
from backend.app.netsafety import UnsafeCameraAddress, check_camera_url
from edge_core.crypto import encrypt_secret

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "password123"

# Reviewed one by one (PHASE12_REPORT.md): every endpoint that answers without a login, and why.
PUBLIC = {
    "auth.register": "create a shop", "auth.login": "sign in", "auth.refresh": "refresh token, not access",
    "account.options": "whether this server sends email", "account.forgot_password": "same answer for every address",
    "account.reset_password": "needs the one-time link",
    "mfa.verify": "second sign-in step; needs the 5-minute token from the password step",
    "subscriptions.list_plans": "public prices", "subscriptions.razorpay_webhook": "signed by Razorpay",
    "partner.public_pricing": "public prices", "api.api_brands": "camera brand list",
    "clearcam.cc_view_emergency_share": "signed, time-limited view link", "openapi.swagger_ui": "API docs",
    "openapi.openapi_json": "API docs", "edge.pair_edge_agent": "one-time pairing code",
    "api.api_feature_registry": "feature status list", "api.api_health": "health check",
    "billing.send_whatsapp_template": "feature-disabled (404)",
}


def _url(rule) -> str:
    url = rule.rule
    for arg in rule.arguments:
        url = url.replace(f"<int:{arg}>", "1").replace(f"<path:{arg}>", "x/y").replace(f"<{arg}>", "x")
    return url


def _api_rules(app):
    return [r for r in sorted(app.url_map.iter_rules(), key=lambda r: r.rule) if r.rule.startswith("/api/")]


def _register(client, email, org="Shop"):
    r = client.post("/api/auth/register", json={"organization_name": org, "name": "Owner", "email": email,
                                                 "password": PASSWORD})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _hdr(token):
    return {"Authorization": f"Bearer {token}"}


def _member(app, org_id, email, role):
    from werkzeug.security import generate_password_hash

    u = User(organization_id=org_id, email=email, name=role.title(), role=role,
             password_hash=generate_password_hash(PASSWORD))
    db.session.add(u)
    db.session.commit()
    return u


# ── 1. No login ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_only_reviewed_endpoints_answer_without_a_login(app, client):
    open_now = set()
    for rule in _api_rules(app):
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if client.open(_url(rule), method=method, json={}).status_code != 401:
                open_now.add(rule.endpoint)
    unexpected = open_now - set(PUBLIC)
    assert not unexpected, f"answer without a login, not reviewed: {sorted(unexpected)}"
    assert set(PUBLIC) <= {r.endpoint for r in _api_rules(app)}, "allowlist names an endpoint that does not exist"


# ── 2. Tokens ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_forged_expired_refresh_deleted_and_cross_shop_tokens_are_refused(app, client):
    a = _register(client, "tok-a@example.com", "A")
    b = _register(client, "tok-b@example.com", "B")
    uid, oid = a["user"]["id"], a["user"]["organization_id"]
    assert client.get("/api/auth/me", headers=_hdr(a["access_token"])).status_code == 200

    other = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "JWT_SECRET_KEY": "z" * 40,
                        "FERNET_KEY": Fernet.generate_key().decode(), "ENABLE_SCHEDULER": False})
    with other.app_context():
        forged = create_access_token(identity=str(uid), additional_claims={"org_id": oid, "role": "owner"})
    from backend.app import netsafety
    netsafety.install(app)  # creating the other app re-pointed the shared camera-address guard
    assert client.get("/api/auth/me", headers=_hdr(forged)).status_code in (401, 422)

    expired = create_access_token(identity=str(uid), additional_claims={"org_id": oid, "role": "owner"},
                                  expires_delta=timedelta(seconds=-5))
    assert client.get("/api/auth/me", headers=_hdr(expired)).status_code == 401
    refresh = create_refresh_token(identity=str(uid), additional_claims={"org_id": oid, "role": "owner"})
    assert client.get("/api/auth/me", headers=_hdr(refresh)).status_code in (401, 422)
    pending = create_access_token(identity=str(uid), additional_claims={"org_id": oid, "role": "owner", "mfa_pending": True})
    r = client.get("/api/cameras", headers=_hdr(pending))
    assert r.status_code == 401 and r.get_json()["reason_code"] == "MFA_REQUIRED"

    # signed by our own key but naming shop B: a token for one shop never acts in another
    cross = create_access_token(identity=str(uid), additional_claims={"org_id": b["user"]["organization_id"], "role": "owner"})
    r = client.get("/api/cameras", headers=_hdr(cross))
    assert r.status_code == 401 and r.get_json()["reason_code"] == "NO_ACCOUNT"

    db.session.delete(db.session.get(User, uid))
    db.session.commit()
    r = client.get("/api/cameras", headers=_hdr(a["access_token"]))
    assert r.status_code == 401 and r.get_json()["reason_code"] == "NO_ACCOUNT"
    assert client.post("/api/auth/refresh", headers=_hdr(a["refresh_token"])).status_code == 401


# ── 3. Roles ─────────────────────────────────────────────────────────────────────────────────────────────────────
def test_every_policy_name_is_a_real_endpoint(app):
    names = {r.endpoint for r in app.url_map.iter_rules()}
    for group in (roles.INSTALLER_WRITE, roles.OWNER_WRITE, roles.READ_MANAGER, roles.READ_OWNER):
        assert group <= names, sorted(group - names)


@pytest.mark.parametrize("role", ["installer", "manager"])
def test_role_matrix_every_endpoint_follows_the_policy(app, client, role):
    reg = _register(client, f"matrix-{role}@example.com")
    _member(app, reg["user"]["organization_id"], f"{role}@example.com", role)
    tok = _login(client, f"{role}@example.com").get_json()["access_token"]
    have = roles.RANK[role]
    wrong = []
    for rule in _api_rules(app):
        if rule.endpoint in PUBLIC:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            need = roles.needed_rank(rule.endpoint, method)
            r = client.open(_url(rule), method=method, json={}, headers=_hdr(tok))
            refused = r.status_code == 403 and (r.get_json(silent=True) or {}).get("reason_code") == "ROLE_REQUIRED"
            if (need > have) != refused:
                wrong.append(f"{method} {rule.rule} need={need} got {r.status_code}")
    assert not wrong, "\n".join(wrong)


def test_a_demotion_applies_to_the_next_request(app, client):
    reg = _register(client, "demote@example.com")
    m = _member(app, reg["user"]["organization_id"], "mgr-demote@example.com", "manager")
    tok = _login(client, "mgr-demote@example.com").get_json()["access_token"]
    assert client.get("/api/audit-logs", headers=_hdr(tok)).status_code == 200
    m.role = "installer"
    db.session.commit()
    assert client.get("/api/audit-logs", headers=_hdr(tok)).status_code == 403  # same token, new role


# ── 4. Tenant isolation ──────────────────────────────────────────────────────────────────────────────────────────
def _snapshot(org_id: int) -> str:
    """A fingerprint of every row shop A owns, skipping columns the server updates by itself."""
    skip = {"last_seen_at", "updated_at", "last_used_at", "status"}
    h = hashlib.sha256()
    for table in db.metadata.sorted_tables:
        col = table.c.id if table.name == "organizations" else table.c.get("organization_id")
        if col is None:
            continue
        cols = [c for c in table.c if c.name not in skip]
        for row in db.session.execute(db.select(*cols).where(col == org_id).order_by(table.c.id)).all():
            h.update(repr((table.name, tuple(row))).encode())
    return h.hexdigest()


def test_shop_b_cannot_read_or_change_shop_a_by_id(app, client):
    a = _register(client, "idor-a@example.com", "Shop A")
    ha = _hdr(a["access_token"])
    site = client.post("/api/sites", headers=ha, json={"name": "A-site"}).get_json()
    cam = client.post("/api/cameras", headers=ha, json={"site_id": site["id"], "name": "A-door",
                                                        "rtsp_url": "rtsp://192.168.1.50/s"}).get_json()
    client.post(f"/api/cameras/{cam['id']}/zones", headers=ha, json={"name": "A-zone", "polygon": [[0, 0], [1, 0], [1, 1]]})
    db.session.add(Event(organization_id=a["user"]["organization_id"], camera_id=cam["id"], type="intrusion",
                         severity="high", snapshot_path=f"org_{a['user']['organization_id']}/snapshots/a.jpg"))
    db.session.commit()
    b = _register(client, "idor-b@example.com", "Shop B")
    hb = _hdr(b["access_token"])
    a_org = a["user"]["organization_id"]
    before = _snapshot(a_org)

    leaks = []
    order = {"GET": 0, "PUT": 1, "PATCH": 1, "POST": 2, "DELETE": 3}
    rules = [(order.get(m, 9), r, m) for r in _api_rules(app) if r.arguments and r.endpoint not in PUBLIC
             for m in r.methods - {"HEAD", "OPTIONS"}]
    for _, rule, method in sorted(rules, key=lambda x: (x[0], x[1].rule)):
        if not any(f"<int:{arg}>" in rule.rule for arg in rule.arguments):
            continue
        r = client.open(_url(rule), method=method, json={}, headers=hb)  # every id = 1: shop A's rows
        body = r.get_data().decode("utf-8", "ignore")
        if 200 <= r.status_code < 300 and re.search(r"A-site|A-door|A-zone|idor-a@|Shop A|org_%d/" % a_org, body):
            leaks.append(f"{method} {rule.rule} -> {r.status_code}")
    assert not leaks, leaks
    assert _snapshot(a_org) == before, "shop B changed shop A's rows"

    r = client.get(f"/api/storage/org_{a_org}/snapshots/a.jpg", headers=hb)
    assert r.status_code == 404
    for evil in (f"org_{b['user']['organization_id']}/../org_{a_org}/snapshots/a.jpg",
                 f"org_{b['user']['organization_id']}/%2e%2e/org_{a_org}/snapshots/a.jpg",
                 f"org_{b['user']['organization_id']}/..%5corg_{a_org}/snapshots/a.jpg"):
        assert client.get(f"/api/storage/{evil}", headers=hb).status_code in (400, 404), evil


def test_rows_never_point_at_another_shops_rows(app, client):
    """Generic check over every foreign key: a row's parent belongs to the same shop."""
    test_shop_b_cannot_read_or_change_shop_a_by_id(app, client)
    bad = []
    for table in db.metadata.sorted_tables:
        if "organization_id" not in table.c:
            continue
        for col in table.c:
            for fk in col.foreign_keys:
                parent = fk.column.table
                if parent.name == "organizations" or "organization_id" not in parent.c:
                    continue
                q = (db.select(table.c.id).select_from(table.join(parent, col == fk.column))
                     .where(table.c.organization_id != parent.c.organization_id))
                if db.session.execute(q).first():
                    bad.append(f"{table.name}.{col.name}")
    assert not bad, bad


# ── 5. Injection ─────────────────────────────────────────────────────────────────────────────────────────────────
SQL_PAYLOADS = ["' OR '1'='1", "1; DROP TABLE users;--", "\" OR 1=1 --", "1 UNION SELECT email FROM users", "%' OR 1=1 #",
                "99999999999999999999", "-1"]


def test_sql_payloads_in_query_strings_do_not_break_or_leak(app, client):
    a = _register(client, "sql-a@example.com", "Secret Shop A")
    b = _register(client, "sql-b@example.com", "Shop B")
    hb = _hdr(b["access_token"])
    errors, leaks = [], []
    for rule in _api_rules(app):
        if "GET" not in rule.methods or rule.arguments or rule.endpoint in PUBLIC:
            continue
        for p in SQL_PAYLOADS:
            for key in ("q", "camera_id", "site_id", "type", "severity", "limit", "since", "until", "action", "before_id",
                        "days", "hours", "period", "date", "start", "end"):
                r = client.get(rule.rule, query_string={key: p}, headers=hb)
                if r.status_code == 500:  # 503 is a deliberate "not set up on this server" answer
                    errors.append(f"{rule.rule}?{key}={p} -> {r.status_code}")
                text = r.get_data().decode("utf-8", "ignore")
                if "sql-a@example.com" in text or "Secret Shop A" in text:
                    leaks.append(f"{rule.rule}?{key}={p}")
    assert not errors, errors[:20]
    assert not leaks, leaks[:20]
    assert User.query.count() == 2 and a


def test_no_sql_is_built_from_strings():
    pattern = re.compile(r"""(text|execute)\(\s*f["']|(text|execute)\([^)]*%\s*\(|(text|execute)\([^)]*\+\s*\w""")
    hits = []
    for path in list((ROOT / "backend").rglob("*.py")) + list((ROOT / "edge_core").rglob("*.py")):
        for no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{path.relative_to(ROOT)}:{no}: {line.strip()}")
    assert not hits, hits


def test_spreadsheet_formulas_in_names_are_neutralised_in_exports(app, client):
    from backend.app import csv_safe

    for evil in ("=HYPERLINK(\"http://x\")", "+1+1", "-2+3", "@SUM(A1)", "\tcmd", "\r=1"):
        assert csv_safe.cell(evil).startswith("'")
    assert csv_safe.cell(42) == 42 and csv_safe.cell(-3.5) == -3.5 and csv_safe.cell("Door") == "Door"

    reg = _register(client, "csv@example.com")
    h = _hdr(reg["access_token"])
    site = client.post("/api/sites", headers=h, json={"name": "S"}).get_json()
    cam = client.post("/api/cameras", headers=h, json={"site_id": site["id"], "name": "=HYPERLINK(\"http://evil\")",
                                                       "rtsp_url": "rtsp://192.168.1.9/s"}).get_json()
    db.session.add(Event(organization_id=reg["user"]["organization_id"], camera_id=cam["id"], type="intrusion",
                         severity="high"))
    db.session.commit()
    for url in ("/api/reports/summary?period=daily&format=csv", "/api/reports/period?period=day&format=csv"):
        r = client.get(url, headers=h)
        if r.status_code == 200 and r.mimetype == "text/csv":
            text = r.get_data(as_text=True)
            assert "=HYPERLINK" in text and ",=HYPERLINK" not in text and "\n=HYPERLINK" not in text, url


def test_raw_html_is_only_inserted_for_server_drawn_qr_codes():
    allowed = {"AddCameraWizardPage.jsx", "SettingsPage.jsx", "PrivacySettings.jsx"}
    found = {}
    for path in (ROOT / "frontend" / "src").rglob("*.jsx"):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"dangerouslySetInnerHTML=\{\{\s*__html:\s*([\w.?]+)", text):
            found.setdefault(path.name, []).append(m.group(1))
    assert set(found) <= allowed, found
    assert all(v.endswith("qr_svg") for vals in found.values() for v in vals), found


# ── 6. SSRF ──────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("url", [
    "rtsp://127.0.0.1/s", "rtsp://127.1/s", "rtsp://2130706433/s", "rtsp://0x7f000001/s", "rtsp://[::1]/s",
    "rtsp://[::ffff:127.0.0.1]/s", "http://localhost/x", "http://169.254.169.254/latest/meta-data",
    "http://metadata.google.internal/", "http://100.100.100.200/", "rtsp://[fe80::1]/s", "rtsp://0.0.0.0/s",
    "rtsp://224.0.0.1/s", "rtsp://255.255.255.255/s", "rtsp://192.168.1.10/s", "rtsp://10.0.0.5/s",
    "rtsp://100.64.1.1/s", "file:///etc/passwd", "gopher://127.0.0.1:25/", "usb://0",
])
def test_unsafe_camera_addresses_are_refused_on_a_cloud_server(url):
    with pytest.raises(UnsafeCameraAddress):
        check_camera_url(url, allow_private=False)


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data", "rtsp://[fe80::1]/s", "http://100.100.100.200/",
                                 "http://[fd00:ec2::254]/", "rtsp://127.0.0.1/s", "http://localhost/", "rtsp://0.0.0.0/s"])
def test_metadata_and_the_server_itself_stay_blocked_even_on_a_shop_network_server(url):
    with pytest.raises(UnsafeCameraAddress):
        check_camera_url(url, allow_private=True)


def test_shop_addresses_pass_only_when_allowed_and_names_are_pinned():
    assert check_camera_url("rtsp://192.168.1.10/s", allow_private=True) == "rtsp://192.168.1.10/s"
    assert check_camera_url("rtsp://8.8.8.8:554/s", allow_private=False) == "rtsp://8.8.8.8:554/s"
    with pytest.raises(UnsafeCameraAddress):  # a public name that resolves inside the network
        check_camera_url("rtsp://cam.example.com/s", allow_private=False, resolver=lambda h: ["10.1.2.3"])
    with pytest.raises(UnsafeCameraAddress):  # any one bad address in the answer is enough
        check_camera_url("rtsp://cam.example.com/s", allow_private=False, resolver=lambda h: ["8.8.8.8", "127.0.0.1"])
    pinned = check_camera_url("rtsp://u:p%40ss@cam.example.com:8554/live?x=1", allow_private=False,
                              resolver=lambda h: ["8.8.4.4"])
    assert pinned == "rtsp://u:p%40ss@8.8.4.4:8554/live?x=1"  # opened at the address that was checked


class _Listener:
    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.hits = 0
        self.stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self.stop:
            try:
                conn, _ = self.sock.accept()
                self.hits += 1
                conn.close()
            except OSError:
                pass

    def close(self):
        self.stop = True
        self.sock.close()


@pytest.fixture()
def cloud_app():
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        a = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "JWT_SECRET_KEY": "c" * 40,
                        "FERNET_KEY": Fernet.generate_key().decode(), "STORAGE_DIR": td, "ENABLE_SCHEDULER": False,
                        "ALLOW_PRIVATE_RTSP_IPS": False, "ALLOW_LOOPBACK_CAMERAS": False})
        with a.app_context():
            db.create_all()
            yield a
            db.session.remove()


def test_camera_endpoints_never_connect_to_the_server_itself(cloud_app):
    c = cloud_app.test_client()
    reg = _register(c, "ssrf@example.com")
    h = _hdr(reg["access_token"])
    site = c.post("/api/sites", headers=h, json={"name": "S"}).get_json()
    lis = _Listener()
    try:
        url = f"rtsp://127.0.0.1:{lis.port}/s"
        r = c.post("/api/cameras", headers=h, json={"site_id": site["id"], "name": "X", "rtsp_url": url})
        assert r.status_code == 400 and r.get_json()["reason_code"] in ("URL_BLOCKED", "URL_INVALID")
        for path, body in (("/api/cameras/test-url", {"rtsp_url": url}),
                           ("/api/cameras/test-url", {"rtsp_url": f"http://127.1:{lis.port}/snap.jpg"}),
                           ("/api/cameras/test-url", {"rtsp_url": "http://169.254.169.254/latest/"})):
            r = c.post(path, headers=h, json=body)
            assert r.status_code in (200, 400), r.get_json()
            assert (r.get_json() or {}).get("success") is not True
        # a camera saved earlier (before this check existed) is still refused when opened
        cam = Camera(organization_id=reg["user"]["organization_id"], site_id=site["id"], name="old",
                     rtsp_url_encrypted=encrypt_secret(url, cloud_app.config["FERNET_KEY"]), rtsp_url_masked="x")
        db.session.add(cam)
        db.session.commit()
        r = c.post(f"/api/cameras/{cam.id}/test", headers=h)
        assert (r.get_json() or {}).get("reason_code") == "URL_BLOCKED" or (r.get_json() or {}).get("success") is not True
        r = c.post("/api/cameras/onvif-discover", headers=h, json={})
        assert r.status_code == 409 and r.get_json()["reason_code"] == "DISCOVERY_ON_SHOP_PC"
        time.sleep(0.5)
        assert lis.hits == 0, "the server connected to its own address"
    finally:
        lis.close()


def test_a_camera_snapshot_redirect_is_not_followed(app):
    from edge_core.stream import grab_snapshot

    reached = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):
            reached.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    target = HTTPServer(("127.0.0.1", 0), Target)

    class Bouncer(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/internal")
            self.end_headers()

        def log_message(self, *a):
            pass

    bouncer = HTTPServer(("127.0.0.1", 0), Bouncer)
    for s in (target, bouncer):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        frame, res = grab_snapshot(f"http://127.0.0.1:{bouncer.server_port}/snap.jpg", timeout_seconds=3.0)
        assert frame is None and res.success is False
        assert reached == []
    finally:
        target.shutdown()
        bouncer.shutdown()


# ── 7. Brute force ───────────────────────────────────────────────────────────────────────────────────────────────
def test_wrong_passwords_lock_the_account_and_unknown_emails_look_the_same(app, client, monkeypatch):
    from backend.app import auth_routes

    auth_routes._fails.clear()
    app.config.update(LOGIN_MAX_FAILS=3, LOGIN_FAIL_WINDOW_S=60)
    _register(client, "brute@example.com")
    for _ in range(3):
        assert _login(client, "brute@example.com", "wrong").status_code == 401
    r = _login(client, "brute@example.com")  # right password, but locked
    assert r.status_code == 429 and r.get_json()["reason_code"] == "ACCOUNT_LOCKED"
    for _ in range(3):
        assert _login(client, "nobody@example.com", "wrong").status_code == 401
    assert _login(client, "nobody@example.com", "wrong").get_json()["reason_code"] == "ACCOUNT_LOCKED"

    calls = []
    real = auth_routes.check_password_hash
    monkeypatch.setattr(auth_routes, "check_password_hash", lambda h, p: calls.append(h) or real(h, p))
    _login(client, "someone-else@example.com", "x")
    assert calls == [auth_routes._DUMMY_HASH]  # the same hashing work as a wrong password for a real account

    auth_routes._fails.clear()
    assert _login(client, "brute@example.com").status_code == 200


def test_mfa_needs_the_password_first_allows_five_tries_and_each_code_once(app, client):
    from backend.app import mfa_routes

    reg = _register(client, "mfa-sec@example.com")
    h = _hdr(reg["access_token"])
    secret = client.post("/api/auth/mfa/setup", headers=h).get_json()["secret"]
    now = time.time()
    assert client.post("/api/auth/mfa/enable", headers=h, json={"otp_code": pyotp.TOTP(secret).at(now)}).status_code == 200
    assert client.post("/api/auth/mfa/setup", headers=h).status_code == 409  # the secret cannot be read again
    stored = db.session.get(User, reg["user"]["id"]).mfa_secret
    assert stored != secret and stored.startswith("gAAAA")  # encrypted at rest

    # the old bypass: an email and a code, no password
    r = client.post("/api/auth/mfa/verify", json={"email": "mfa-sec@example.com", "otp_code": pyotp.TOTP(secret).at(now + 30)})
    assert r.status_code == 401 and "access_token" not in (r.get_json() or {})

    first = _login(client, "mfa-sec@example.com").get_json()
    assert first["mfa_required"] is True and "access_token" not in first and "refresh_token" not in first
    for i in range(mfa_routes.MAX_CODE_TRIES):
        assert client.post("/api/auth/mfa/verify", json={"mfa_token": first["mfa_token"], "otp_code": "000000"}).status_code == 401
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": first["mfa_token"], "otp_code": pyotp.TOTP(secret).at(now + 30)})
    assert r.status_code == 429  # right code, but this sign-in attempt is used up

    second = _login(client, "mfa-sec@example.com").get_json()
    good = pyotp.TOTP(secret).at(now + 30)
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": second["mfa_token"], "otp_code": good})
    assert r.status_code == 200 and r.get_json()["access_token"]
    third = _login(client, "mfa-sec@example.com").get_json()
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": third["mfa_token"], "otp_code": good})
    assert r.status_code == 401  # the same code a second time
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": second["mfa_token"], "otp_code": pyotp.TOTP(secret).at(now + 60)})
    assert r.status_code == 429  # a pending token works once
    assert client.get("/api/cameras", headers=_hdr(third["mfa_token"])).status_code == 401


def test_the_per_address_limit_applies_to_sign_in(app, client):
    app.config.update(RATE_LIMIT_ENABLED=True, RATE_LIMIT_MAX_REQUESTS=5)
    codes = [_login(client, f"rl{i}@example.com", "x").status_code for i in range(8)]
    assert codes[:5] == [401] * 5 and 429 in codes[5:]


def test_old_plain_mfa_secrets_still_work_and_are_encrypted_on_use(app, client):
    reg = _register(client, "legacy-mfa@example.com")
    u = db.session.get(User, reg["user"]["id"])
    plain = pyotp.random_base32()
    u.mfa_secret, u.mfa_enabled = plain, True  # as stored before Phase 12
    db.session.commit()
    tok = _login(client, "legacy-mfa@example.com").get_json()["mfa_token"]
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": tok, "otp_code": pyotp.TOTP(plain).now()})
    assert r.status_code == 200
    db.session.expire_all()
    assert db.session.get(User, u.id).mfa_secret.startswith("gAAAA")
    assert Organization.query.count() == 1 and Site.query.count() >= 0


def test_mjpeg_cameras_still_work_on_the_server_without_ffmpeg(app):
    """The server reads http cameras itself now (no FFmpeg): an MJPEG stream gives its first whole picture."""
    import cv2
    import numpy as np

    from edge_core.stream import grab_snapshot

    frames = [cv2.imencode(".jpg", np.full((240, 320, 3), v, np.uint8))[1].tobytes() for v in (30, 90, 150)]

    class Mjpeg(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            for jpg in frames:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg) + jpg + b"\r\n")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Mjpeg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        frame, res = grab_snapshot(f"http://127.0.0.1:{srv.server_port}/video", timeout_seconds=3.0)
        assert res.success and frame.shape == (240, 320, 3) and abs(int(frame.mean()) - 30) <= 3
    finally:
        srv.shutdown()
