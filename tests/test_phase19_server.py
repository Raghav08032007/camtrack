"""What changes when CamTrack runs on a public server behind an https proxy. The kit itself is proven by
deploy/test_server.sh, on a real throwaway machine."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

import backend.app as app_module
from backend import healthcheck
from backend.app import create_app

ROOT = Path(__file__).resolve().parents[1]


def make(tmp_path, **config):
    return create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'a.db'}", "FERNET_KEY": Fernet.generate_key().decode(),
                       "JWT_SECRET_KEY": "x" * 40, "STORAGE_DIR": str(tmp_path / "s"), "ENABLE_SCHEDULER": False, **config})


def attempts(app, forwarded):
    client = app.test_client()
    return [client.post("/api/auth/login", json={}, headers={"X-Forwarded-For": f}).status_code for f in forwarded]


def test_behind_the_proxy_each_visitor_has_their_own_sign_in_limit(tmp_path):
    app = make(tmp_path, TRUSTED_PROXIES=1, RATE_LIMIT_ENABLED=True, RATE_LIMIT_MAX_REQUESTS=3)
    assert attempts(app, ["1.1.1.1"] * 4)[-1] == 429
    assert attempts(app, ["2.2.2.2"])[0] != 429  # another shop is not locked out with them
    # only the address the proxy itself added counts, not what a visitor claims in front of it
    assert attempts(app, ["7.7.7.7, 1.1.1.1"])[0] == 429


def test_without_a_proxy_a_claimed_address_is_ignored(tmp_path):
    app = make(tmp_path, RATE_LIMIT_ENABLED=True, RATE_LIMIT_MAX_REQUESTS=3)
    assert attempts(app, [f"1.1.1.{n}" for n in range(4)])[-1] == 429


def test_a_restarted_server_gives_shops_time_before_calling_them_offline(tmp_path, monkeypatch):
    class Jobs:
        running, jobs = False, {}

        def add_job(self, id, next_run_time=None, **_):
            self.jobs[id] = next_run_time

        def start(self):
            pass

    monkeypatch.setattr(app_module, "bg_scheduler", Jobs())
    make(tmp_path, TESTING=False, ENABLE_SCHEDULER=True, ENABLE_ALERT_WORKER=False, CAMERA_OFFLINE_SECONDS=90)
    for job in ("offline_camera_sweeper", "offline_site_alerts", "offline_camera_alerts"):
        assert timedelta(seconds=80) < Jobs.jobs[job] - datetime.now() <= timedelta(seconds=90)


@pytest.fixture()
def health(tmp_path, monkeypatch):
    monkeypatch.setattr(healthcheck, "COUNT", tmp_path / "count")
    stops = []

    def check(ok):
        monkeypatch.setattr(healthcheck, "answers", lambda url: ok)
        return healthcheck.main(stop=lambda: stops.append(1)), len(stops)

    return check


def test_a_stuck_server_is_restarted_after_five_failures_in_a_row(health):
    assert [health(False) for _ in range(4)] == [(1, 0)] * 4
    assert health(True) == (0, 0)  # it recovered: counting starts again
    assert [health(False)[1] for _ in range(5)] == [0, 0, 0, 0, 1]
    assert health(False) == (1, 1)


def test_the_pages_have_no_inline_script():
    """The server's page rules (deploy/Caddyfile) forbid inline scripts, so one here would silently not run."""
    import re

    page = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert all("src=" in tag for tag in re.findall(r"<script[^>]*>", page))
    assert "script-src" not in (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")


# -- cameras behind a shop PC, seen from a server that cannot reach them ---------------------------------------------
@pytest.fixture()
def hosted(app, client, monkeypatch):
    """A public server, a shop with one camera on its own network, and the shop PC's side of the live view."""
    import threading
    import time

    import cv2
    import numpy as np

    from backend.app import live_view, routes
    from backend.app.edge_routes import hash_api_key
    from backend.app.extensions import db
    from backend.app.models import Camera, EdgeAgent, Organization
    from edge_core.crypto import encrypt_secret

    app.config.update(ALLOW_PRIVATE_RTSP_IPS=False, ALLOW_LOOPBACK_CAMERAS=False)

    def opened(*_a, **_k):
        raise AssertionError("the server opened the shop's camera itself")

    monkeypatch.setattr(live_view, "grab_snapshot", opened)
    monkeypatch.setattr(routes, "test_connection", opened)
    reg = client.post("/api/auth/register", json={"organization_name": "S", "name": "O", "email": "o@example.com", "password": "Throwaway-9"}).json
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    org = Organization.query.one()
    site = client.get("/api/sites", headers=headers).json["sites"][0]["id"]
    agent = EdgeAgent(organization_id=org.id, site_id=site, name="PC", api_key_hash=hash_api_key("k"), last_heartbeat_at=live_view_now())
    db.session.add(agent)
    db.session.flush()
    cam = Camera(organization_id=org.id, site_id=site, name="Door", edge_agent_id=agent.id, status="online", last_seen_at=live_view_now(),
                 rtsp_url_encrypted=encrypt_secret("rtsp://u:p@192.168.1.9/s", app.config["FERNET_KEY"]), rtsp_url_masked="rtsp://192.168.1.9/s")
    db.session.add(cam)
    db.session.commit()
    cam_id, stop = cam.id, threading.Event()

    class Shop:
        value = 200  # how bright the shop's picture is
        sends = True

        def set_box_offline(self):
            EdgeAgent.query.one().last_heartbeat_at = live_view_now() - timedelta(minutes=10)
            db.session.commit()

    shop = Shop()
    shop.headers, shop.cam = headers, cam_id
    with app.app_context():
        hub = live_view.hub()

    def pc():  # sends a picture only while the server says that somebody wants one, like the real program
        while not stop.wait(0.05):
            if shop.sends and hub.watching(cam_id):
                hub.put(cam_id, cv2.imencode(".jpg", np.full((90, 160, 3), shop.value, np.uint8))[1].tobytes(), "agent")

    thread = threading.Thread(target=pc, daemon=True)
    thread.start()
    yield shop
    stop.set()
    thread.join(5)
    time.sleep(0)


def live_view_now():
    from backend.app.scheduler import utcnow

    return utcnow()


def test_the_zone_picture_comes_through_the_shop_pc_and_is_fresh(client, hosted):
    import cv2
    import numpy as np

    def brightness():
        res = client.get(f"/api/cameras/{hosted.cam}/snapshot", headers=hosted.headers)
        assert res.status_code == 200 and res.mimetype == "image/jpeg"
        return int(cv2.imdecode(np.frombuffer(res.data, np.uint8), cv2.IMREAD_COLOR).mean())

    assert abs(brightness() - 200) < 5
    hosted.value = 60  # the scene changed: the picture kept from before must not be shown again
    assert abs(brightness() - 60) < 5


def test_the_test_button_and_checks_work_through_the_shop_pc(client, hosted):
    url = f"/api/cameras/{hosted.cam}"
    res = client.post(f"{url}/test", headers=hosted.headers).json
    assert res["success"] and (res["width"], res["height"]) == (160, 90) and res["camera"]["status"] == "online"
    for check in ("queue-check", "placement-coach", "fire-smoke"):
        assert client.post(f"{url}/{check}", headers=hosted.headers, json={}).status_code in (200, 201), check


def test_a_failed_test_never_marks_a_shop_pcs_camera_offline(client, hosted, monkeypatch):
    from backend.app import live_view

    hosted.sends = False
    monkeypatch.setattr(live_view.camera_frame, "__defaults__", (0.3,))
    res = client.post(f"/api/cameras/{hosted.cam}/test", headers=hosted.headers).json
    assert (res["success"], res["reason_code"], res["camera"]["status"]) == (False, "NO_FRAMES", "online")
    hosted.set_box_offline()
    res = client.post(f"/api/cameras/{hosted.cam}/test", headers=hosted.headers).json
    assert (res["success"], res["reason_code"]) == (False, "BOX_OFFLINE") and "box is offline" in res["fix_message"]
    assert client.get(f"/api/cameras/{hosted.cam}/snapshot", headers=hosted.headers).status_code == 502


def test_typing_a_shop_address_on_a_hosted_server_says_what_to_do(client, hosted):
    for address in ("rtsp://192.168.1.9/s", "rtsp://localhost/s"):
        res = client.post("/api/cameras", headers=hosted.headers, json={"name": "X", "rtsp_url": address})
        assert res.status_code == 400 and "Use Add cameras" in res.json["error"]


def test_the_shop_pc_sends_live_pictures_over_one_connection(monkeypatch):
    import sys
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from types import SimpleNamespace

    import numpy as np

    monkeypatch.syspath_prepend(str(ROOT / "edge-agent"))
    sys.modules.pop("agent", None)
    import agent

    callers = []

    class Server(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            callers.append(self.client_address)
            self.send_response(200)
            self.send_header("Content-Length", "18")
            self.end_headers()
            self.wfile.write(b'{"continue": true}')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    worker = SimpleNamespace(camera_id=1, live_until=0.0, live_frame=None, privacy_blur=False)
    relay = agent.LiveRelay(f"http://127.0.0.1:{server.server_port}", {}, {1: worker})
    relay.request([1])
    for number in range(4):
        worker.live_frame = (np.zeros((90, 160, 3), np.uint8), number)
        assert relay.send_once() == 1
    server.shutdown()
    assert len(callers) == 4 and len(set(callers)) == 1
