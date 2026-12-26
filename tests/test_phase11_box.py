"""Phase 11: CamTrack Box first-boot page (PIN, pairing, lockout, no secrets shown) and agent supervisor."""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import yaml

from backend.app import edge_routes
from tests.test_phase2_live_run import _register

EDGE_DIR = Path(__file__).resolve().parents[1] / "edge-agent"
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))

import agent as agent_mod  # noqa: E402
import box_setup  # noqa: E402

PIN = "48213907"


class _Resp:
    def __init__(self, r):
        self.status_code, self.ok, self._j, self.text = r.status_code, r.status_code < 400, r.get_json(), r.get_data(as_text=True)

    def json(self):
        return self._j


@pytest.fixture()
def server(client, monkeypatch):
    """Route the agent's pairing request into the test server."""
    def post(url, json=None, timeout=None, **kw):
        assert url.startswith("http://camtrack.test/"), url
        return _Resp(client.post(url.replace("http://camtrack.test", ""), json=json))
    monkeypatch.setattr(agent_mod.requests, "post", post)
    edge_routes._PAIR_ATTEMPTS.clear()
    return client


def _code(client, email):
    h = _register(client, email)
    site = client.get("/api/sites", headers=h).get_json()["sites"][0]
    return h, client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]


def _box(tmp_path, run_agent=False, agent_cmd=None, pin=PIN):
    pin_file = tmp_path / "box-pin"
    if pin is not None:
        pin_file.write_text(pin + "\n", encoding="utf-8")
    return box_setup.Box(tmp_path / "config.yaml", pin_file, "http://camtrack.test", run_agent, allow_http=True,
                         agent_cmd=agent_cmd)


def _http(port, path, form=None):
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", data=data, timeout=10) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def test_box_pairs_with_pin_and_code_and_never_shows_the_key(server, tmp_path):
    h, code = _code(server, "box1@example.com")
    box = _box(tmp_path)
    httpd = box_setup.serve(box, "127.0.0.1", 0)
    port = httpd.server_address[1]
    try:
        st, page, headers = _http(port, "/")
        assert st == 200 and "Not paired yet" in page and 'name="pin"' in page
        assert headers["X-Frame-Options"] == "DENY" and "default-src 'none'" in headers["Content-Security-Policy"]
        st, page, _ = _http(port, "/pair", {"pin": "00000000", "code": code, "server": "http://camtrack.test"})
        assert st == 400 and "Wrong PIN. 4 tries left." in page and not box.paired()
        st, page, _ = _http(port, "/pair", {"pin": PIN, "code": "bad", "server": "http://camtrack.test"})
        assert st == 400 and "6 letters and numbers" in page
        st, page, _ = _http(port, "/pair", {"pin": PIN, "code": code.lower(), "server": "http://camtrack.test"})
        assert st == 200 and "Paired." in page, page
        cfg = yaml.safe_load((tmp_path / "config.yaml").read_text(encoding="utf-8"))
        assert cfg["api_key"] and cfg["backend_url"] == "http://camtrack.test"
        st, page, _ = _http(port, "/")
        assert "Paired with http://camtrack.test" in page and 'name="pin"' not in page
        status = json.loads(_http(port, "/status.json")[1])
        assert status["paired"] is True and status["seconds_to_pair"] is not None
        for body in (page, json.dumps(status)):
            assert cfg["api_key"] not in body and PIN not in body
        # the app sees the box
        agents = server.get("/api/edge-agents", headers=h).get_json()
        assert len(agents.get("agents", agents.get("edge_agents", []))) == 1
        # paired boxes refuse a second pairing
        assert "already paired" in _http(port, "/pair", {"pin": PIN, "code": code})[1]
    finally:
        httpd.shutdown()
        box.stop()


def test_wrong_pins_lock_the_form_and_no_pin_file_means_no_pairing(server, tmp_path):
    _, code = _code(server, "box2@example.com")
    box = _box(tmp_path)
    msgs = [box.pair("11111111", code, "")[1] for _ in range(5)]
    assert msgs[-1] == "Wrong PIN. The form is locked for 10 minutes."
    ok, msg = box.pair(PIN, code, "")  # even the right PIN waits out the lock
    assert not ok and "Too many wrong PINs" in msg and not box.paired()
    box.locked_until = 0
    assert box.pair(PIN, code, "")[0] is True

    for sub, pin in (("nopin", None), ("short", "123")):  # missing or too-short PIN: the box fails closed
        (tmp_path / sub).mkdir()
        ok, msg = _box(tmp_path / sub, pin=pin).pair(pin or "", code, "")
        assert not ok and "no setup PIN" in msg


def test_server_must_be_https_unless_testing(tmp_path):
    box = box_setup.Box(tmp_path / "c.yaml", tmp_path / "pin", "", False, allow_http=False)
    (tmp_path / "pin").write_text(PIN, encoding="utf-8")
    assert "must start with https://" in box.pair(PIN, "ABC123", "http://example.com")[1]
    assert "server address" in box.pair(PIN, "ABC123", "")[1]


def test_supervisor_starts_the_agent_after_pairing_and_restarts_it(server, tmp_path):
    _, code = _code(server, "box3@example.com")
    marker = tmp_path / "starts.txt"
    cmd = [sys.executable, "-c", f"open(r'{marker}','a').write('x'); import time; time.sleep(0.5)"]  # exits quickly
    box = _box(tmp_path, run_agent=True, agent_cmd=cmd)
    box.restart_delay_s = 0.2
    import threading
    t = threading.Thread(target=box.supervise, kwargs={"tick_s": 0.1}, daemon=True)
    t.start()
    try:
        time.sleep(0.5)
        assert box.agent_starts == 0  # nothing runs before pairing
        assert box.pair(PIN, code, "")[0] is True
        deadline = time.time() + 15
        while time.time() < deadline and box.agent_starts < 3:
            time.sleep(0.1)
        assert box.agent_starts >= 3 and box.last_exit == 0
        assert len(marker.read_text()) >= 2
    finally:
        box.stop()
