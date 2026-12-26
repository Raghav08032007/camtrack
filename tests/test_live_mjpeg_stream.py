"""Phase 3: live view (replaces the old MJPEG stream that put the login token in the URL and fell behind).

Direct mode: one shared reader per camera reads every frame; the browser polls for the newest JPEG.
Agent relay: the camera's edge agent sends frames only while someone is watching.
"""

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from backend.app.extensions import db
from backend.app.live_view import LiveHub, VIEWER_TTL_S, hub
from backend.app.models import Camera, EdgeAgent, Organization
from tests.test_phase2_live_run import _paired_camera, _register

EDGE_DIR = Path(__file__).resolve().parents[1] / "edge-agent"
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))


class _FakeCap:
    """A camera that sends numbered frames; frame i is a flat grey of value 10*i."""

    def __init__(self, _url, frames=400, opened=True, delay=0.01):
        self.i, self.frames, self.opened, self.delay = 0, frames, opened, delay

    def isOpened(self):
        return self.opened

    def read(self):
        if self.i >= self.frames:
            return False, None
        self.i += 1
        time.sleep(self.delay)  # ~100 FPS camera
        return True, np.full((720, 1280, 3), (10 * self.i) % 250, np.uint8)

    def release(self):
        pass


def _direct_camera(client, email):
    h = _register(client, email)
    site = client.post("/api/sites", json={"name": "Main"}, headers=h).get_json()
    cam = client.post("/api/cameras", json={"name": "Front", "rtsp_url": "rtsp://192.168.1.50:554/s1",
                                            "site_id": site["id"]}, headers=h).get_json()
    return h, cam["id"]


def test_stream_url_points_at_the_live_api_and_is_tenant_scoped(client, app):
    h1, cam_id = _direct_camera(client, "live1@test.com")
    h2, _ = _direct_camera(client, "live2@test.com")
    info = client.get(f"/api/cameras/{cam_id}/stream-url", headers=h1).get_json()
    assert info["live_mode"] == "direct" and info["live_frame_url"] == f"/api/cameras/{cam_id}/live/frame"
    assert "token" not in str(info) and "hls_url" not in info
    assert client.get(f"/api/cameras/{cam_id}/stream-url", headers=h2).status_code == 404
    assert client.post(f"/api/cameras/{cam_id}/live/start", headers=h2).status_code == 404
    assert client.get(f"/api/cameras/{cam_id}/live/frame", headers=h2).status_code == 404
    assert client.get(f"/api/cameras/{cam_id}/live/frame").status_code == 401  # login header required
    assert client.get(f"/api/cameras/{cam_id}/mjpeg?token=x").status_code == 404  # old stream is gone


def test_direct_live_view_serves_the_newest_frame_and_never_falls_behind(client, app):
    caps = []
    app.config["LIVE_OPEN_CAPTURE"] = lambda url: caps.append(_FakeCap(url)) or caps[-1]
    h, cam_id = _direct_camera(client, "direct@test.com")
    db.session.get(Organization, db.session.get(Camera, cam_id).organization_id).privacy_blur_default = False
    db.session.commit()
    t0 = time.monotonic()
    start = client.post(f"/api/cameras/{cam_id}/live/start", headers=h).get_json()
    assert start["mode"] == "direct" and start["face_blur"] is False
    seqs, frames = [], []
    for _ in range(6):
        r = client.get(f"/api/cameras/{cam_id}/live/frame?after={seqs[-1] if seqs else 0}&wait=2", headers=h)
        assert r.status_code == 200 and r.mimetype == "image/jpeg"
        assert r.headers["X-Frame-Source"] == "direct"
        assert int(r.headers["X-Frame-Age-Ms"]) < 1000
        seqs.append(int(r.headers["X-Frame-Seq"]))
        frames.append(cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR))
    assert seqs == sorted(set(seqs))  # every reply is newer than the last
    assert frames[0].shape[1] == 960  # downscaled for the browser
    # The reader keeps up with the camera instead of sleeping between reads, which is what made the old
    # stream fall further and further behind (it read one frame per FRAME_INTERVAL_S). Compared with that
    # old rate rather than the fake camera's ideal 100 a second: sleep(0.01) takes about 15 ms on Windows,
    # and a busy machine (measured: 19 reads a second) must not fail a test that is about the design.
    from backend.app.live_view import FRAME_INTERVAL_S
    elapsed = time.monotonic() - t0
    assert caps[0].i >= 3 * elapsed / FRAME_INTERVAL_S, (caps[0].i, elapsed)
    # A second viewer does not open a second camera connection.
    client.post(f"/api/cameras/{cam_id}/live/start", headers=h)
    assert len(caps) == 1


def test_direct_live_view_blurs_or_hides_faces_when_the_shop_asks(client, app, monkeypatch):
    app.config["LIVE_OPEN_CAPTURE"] = lambda url: _FakeCap(url)
    h, cam_id = _direct_camera(client, "blur@test.com")  # face blur is on by default
    calls = []
    import backend.app.live_view as lv
    real = lv.blur_or_hide
    monkeypatch.setattr(lv, "blur_or_hide", lambda f: calls.append(1) or real(f))
    assert client.post(f"/api/cameras/{cam_id}/live/start", headers=h).get_json()["face_blur"] is True
    for _ in range(4):  # like the browser, ask again if the first picture (and the face detector) is not ready yet
        r = client.get(f"/api/cameras/{cam_id}/live/frame?wait=2", headers=h)
        if r.status_code == 200:
            break
    assert r.status_code == 200 and calls


def test_camera_that_does_not_answer_says_so(client, app):
    app.config["LIVE_OPEN_CAPTURE"] = lambda url: _FakeCap(url, opened=False)
    h, cam_id = _direct_camera(client, "deadcam@test.com")
    client.post(f"/api/cameras/{cam_id}/live/start", headers=h)
    r = client.get(f"/api/cameras/{cam_id}/live/frame?wait=2", headers=h)
    assert r.status_code == 502 and "did not answer" in r.get_json()["error"]


def test_reader_stops_after_the_last_viewer_leaves():
    clock = [1000.0]
    h = LiveHub(clock=lambda: clock[0])
    h.touch(7)
    assert h.watching(7) and h.wanted([7, 8]) == [7]
    clock[0] += VIEWER_TTL_S + 0.1
    assert not h.watching(7) and h.wanted([7]) == []


def test_a_new_viewer_is_not_shown_the_picture_left_from_last_time():
    clock = [1000.0]
    h = LiveHub(clock=lambda: clock[0])
    h.touch(7)
    h.put(7, b"\xff\xd8old", "agent")
    assert h.get(7, after=0, wait_s=0)[0][1] == b"\xff\xd8old"
    h.touch(7)  # the same viewer polling again keeps the frame
    assert h.get(7, after=0, wait_s=0)[0] is not None
    clock[0] += VIEWER_TTL_S + 60  # everyone left; someone opens live view a minute later
    h.touch(7)
    assert h.get(7, after=0, wait_s=0) == (None, "")  # waits for a fresh frame instead
    h.put(7, b"\xff\xd8new", "agent")
    assert h.get(7, after=0, wait_s=0)[0][1] == b"\xff\xd8new"


def test_agent_relay_sends_frames_only_while_someone_watches(client, app):
    from agent import LiveRelay

    h, cam, agent, key = _paired_camera(client, "relay@test.com")
    db.session.get(Organization, cam.organization_id).privacy_blur_default = False
    db.session.commit()
    client.get("/api/edge/commands", headers=key)  # the agent is polling, so it is online
    assert client.post(f"/api/cameras/{cam.id}/live/start", headers=h).get_json()["mode"] == "agent"
    poll = client.get("/api/edge/commands", headers=key).get_json()
    assert poll["live_cameras"] == [cam.id]

    class _Worker:
        camera_id, live_until, live_frame = cam.id, 0.0, None

    w = _Worker()

    class _R:
        def __init__(self, r):
            self.status_code, self._j = r.status_code, r.get_json()

        def json(self):
            return self._j

    def post(url, data, headers, timeout):
        return _R(client.post(url.replace("http://srv", ""), data=data, headers=headers))

    relay = LiveRelay("http://srv", key, {cam.id: w}, post=post)
    relay.request(poll["live_cameras"])
    w.live_frame = (np.full((1080, 1920, 3), 90, np.uint8), 1)  # (frame, frame number)
    assert relay.send_once() == 1
    assert relay.send_once() == 0  # the same frame is not sent twice
    r = client.get(f"/api/cameras/{cam.id}/live/frame?wait=0", headers=h)
    assert r.status_code == 200 and r.headers["X-Frame-Source"] == "agent"
    assert cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR).shape[1] == 960

    # The viewer leaves: the server says stop, and the agent stops sending.
    hub()._cams[cam.id].viewer_seen -= VIEWER_TTL_S + 1
    w.live_frame = (np.full((1080, 1920, 3), 91, np.uint8), 2)
    relay.send_once()
    assert w.live_until == 0.0 and w.live_frame is None
    assert client.get("/api/edge/commands", headers=key).get_json()["live_cameras"] == []


def test_agent_frames_are_checked_and_scoped(client, app):
    h, cam, agent, key = _paired_camera(client, "relay2@test.com")
    other_h, other_cam, other_agent, other_key = _paired_camera(client, "relay3@test.com")
    jpeg = cv2.imencode(".jpg", np.zeros((10, 10, 3), np.uint8))[1].tobytes()
    url = f"/api/edge/cameras/{cam.id}/live-frame"
    assert client.post(url, data=jpeg, headers={"Content-Type": "image/jpeg"}).status_code == 401
    assert client.post(url, data=jpeg, headers={**other_key, "Content-Type": "image/jpeg"}).status_code == 404
    assert client.post(url, data=b"not a jpeg", headers={**key, "Content-Type": "image/jpeg"}).status_code == 400
    assert client.post(url, data=jpeg, headers={**key, "Content-Type": "image/jpeg"}).get_json() == {"continue": False}


def test_live_view_is_refused_while_the_box_is_offline(client, app):
    h, cam, agent, key = _paired_camera(client, "offline-box@test.com")
    db.session.get(EdgeAgent, agent.id).last_heartbeat_at = None
    db.session.commit()
    r = client.post(f"/api/cameras/{cam.id}/live/start", headers=h)
    assert r.status_code == 409 and "offline" in r.get_json()["error"]


def test_with_face_blur_on_the_agent_blurs_before_sending_and_the_server_blurs_what_it_was_not_told_about(
        client, app, monkeypatch):
    import agent as agent_mod
    from agent import LiveRelay

    h, cam, ag, key = _paired_camera(client, "blur-live@test.com")  # face blur is on by default
    client.get("/api/edge/commands", headers=key)
    client.post(f"/api/cameras/{cam.id}/live/start", headers=h)
    calls = {"agent": 0, "server": 0}

    def agent_blur(frame):
        calls["agent"] += 1
        return np.zeros_like(frame)

    monkeypatch.setattr(agent_mod, "blur_frame", agent_blur)
    import backend.app.live_view as lv

    def server_blur(frame):
        calls["server"] += 1
        return np.zeros_like(frame)

    monkeypatch.setattr(lv, "blur_or_hide", server_blur)

    class _Worker:
        camera_id, live_until, live_frame, privacy_blur = cam.id, 0.0, None, True

    class _R:
        def __init__(self, r):
            self.status_code, self._j = r.status_code, r.get_json()

        def json(self):
            return self._j

    w = _Worker()
    relay = LiveRelay("http://srv", key, {cam.id: w},
                      post=lambda url, data, headers, timeout: _R(client.post(url.replace("http://srv", ""), data=data, headers=headers)))
    relay.request([cam.id])
    w.live_frame = (np.full((360, 640, 3), 200, np.uint8), 1)
    assert relay.send_once() == 1
    assert calls == {"agent": 1, "server": 0}  # blurred on the shop PC; the server trusts the box's header
    r = client.get(f"/api/cameras/{cam.id}/live/frame?wait=0", headers=h)
    assert cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR).max() < 10

    # an agent that does not say it blurred (an older one): the server blurs instead
    jpeg = cv2.imencode(".jpg", np.full((40, 40, 3), 200, np.uint8))[1].tobytes()
    client.post(f"/api/edge/cameras/{cam.id}/live-frame", data=jpeg, headers={**key, "Content-Type": "image/jpeg"})
    assert calls["server"] == 1


def test_config_carries_the_blur_setting_and_a_change_reaches_the_agent(client, app):
    h, cam, ag, key = _paired_camera(client, "blur-config@test.com")
    from edge_core.crypto import encrypt_secret

    cam.rtsp_url_encrypted = encrypt_secret("rtsp://u:p@192.168.1.64:554/s", app.config["FERNET_KEY"])
    db.session.commit()
    before = client.get("/api/edge/config", headers=key).get_json()
    assert before["privacy_blur"] is True
    db.session.get(Organization, cam.organization_id).privacy_blur_default = False
    db.session.commit()
    after = client.get("/api/edge/config", headers=key).get_json()
    assert after["privacy_blur"] is False and after["config_rev"] != before["config_rev"]


def test_two_boxes_at_one_site_never_run_the_same_camera(client, app):
    from backend.app import edge_routes

    h, cam, ag, key = _paired_camera(client, "two-boxes@test.com")
    code = client.post(f"/api/sites/{cam.site_id}/pairing-code", headers=h, json={}).get_json()["code"]
    edge_routes._PAIR_ATTEMPTS.clear()
    second = client.post("/api/edge/pair", json={"code": code, "agent_name": "Second PC"}).get_json()
    ag2 = db.session.get(EdgeAgent, second["agent_id"])
    typed = Camera(organization_id=cam.organization_id, site_id=cam.site_id, name="Typed URL", rtsp_url_encrypted="x",
                   rtsp_url_masked="rtsp://***@192.168.1.70/")
    db.session.add(typed)
    db.session.commit()
    first_runs = {c.id for c in edge_routes._agent_cameras(ag)}
    second_runs = {c.id for c in edge_routes._agent_cameras(ag2)}
    assert cam.id in first_runs and cam.id not in second_runs  # added through the first box
    assert not (first_runs & second_runs) and typed.id in first_runs | second_runs  # the typed one: exactly one box
