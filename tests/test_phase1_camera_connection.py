"""Phase 1 unit/contract tests: brand library, RTSP auth probing, ONVIF stream lookup,
discovery parsing, camera health states. Fake devices only: these do NOT prove real-camera support."""

import cv2
import numpy as np
import pytest

from edge_core.camera_probe import probe_camera
from edge_core.discovery import find_device, parse_arp_output, parse_probe_match
from edge_core.health import CameraHealthMonitor
from edge_core.onvif_client import OnvifError, resolve_stream
from edge_core.rtsp_client import classify, rtsp_request
from edge_core.rtsp_library import build_url, candidate_paths
from edge_core.stream import build_rtsp_url, validate_rtsp_url
from tests.fixtures.fake_devices import FakeOnvifCamera, FakeRtspServer


@pytest.fixture()
def rtsp():
    srv = FakeRtspServer(user="admin", password="p@ss:w#rd/1")
    yield srv
    srv.close()


def _free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# --- brand library -----------------------------------------------------------------

def test_build_url_percent_encodes_special_password_characters():
    url = build_url("192.168.1.20", "/stream1", "admin", "p@ss:w#rd/1", 554)
    assert url == "rtsp://admin:p%40ss%3Aw%23rd%2F1@192.168.1.20:554/stream1"
    assert "p%40ss" in build_rtsp_url("hikvision", "192.168.1.20", "admin", "p@ss")


def test_candidate_paths_brand_first_then_documented_and_formatted():
    paths = candidate_paths("HIKVISION", channel=2, stream="sub")
    assert paths[0]["path"] == "/Streaming/Channels/202"
    assert paths[0]["verified"] == "vendor_doc"
    reolink = candidate_paths("reolink", channel=1)
    assert reolink[0]["path"] == "/Preview_01_main"
    unknown = candidate_paths(None)
    verified_rank = [p["verified"] for p in unknown]
    assert verified_rank.index("unverified") > verified_rank.index("vendor_doc")
    assert len({p["path"] for p in unknown}) == len(unknown)


def test_usb_source_allowed_only_on_site():
    assert validate_rtsp_url("usb://0", allow_private_ips=True)[0] is True
    assert validate_rtsp_url("usb://0", allow_private_ips=False)[0] is False
    assert validate_rtsp_url("usb://x", allow_private_ips=True)[0] is False


# --- RTSP DESCRIBE with digest auth ------------------------------------------------

def test_rtsp_describe_distinguishes_ok_wrong_password_wrong_path_and_unreachable(rtsp):
    ok = rtsp_request(build_url("127.0.0.1", "/Streaming/Channels/101", "admin", "p@ss:w#rd/1", rtsp.port))
    assert classify(ok) == "OK"
    assert ok.server == "Hikvision-Webs"
    assert classify(rtsp_request(build_url("127.0.0.1", "/nope", "admin", "p@ss:w#rd/1", rtsp.port))) == "NOT_FOUND"
    assert classify(rtsp_request(build_url("127.0.0.1", "/Streaming/Channels/101", "admin", "wrong", rtsp.port))) == "AUTH_FAILED"
    assert classify(rtsp_request(build_url("127.0.0.1", "/Streaming/Channels/101", port=rtsp.port))) == "AUTH_REQUIRED"
    assert classify(rtsp_request(build_url("127.0.0.1", "/", port=_free_port()), timeout=1)) in ("UNREACHABLE", "TIMEOUT")


def test_probe_finds_path_without_brand_and_records_it(rtsp):
    res = probe_camera("127.0.0.1", "admin", "p@ss:w#rd/1", rtsp_port=rtsp.port, verify=False)
    assert res["ok"] is True
    assert res["path"] == "/Streaming/Channels/101"
    assert res["path_verified"] == "vendor_doc"
    assert "p%40ss" in res["rtsp_url"] and "****" in res["rtsp_url_masked"]


def test_a_slow_password_refusal_still_reads_as_a_wrong_password():
    # MediaMTX pauses 2 s before refusing a wrong password and busy cameras can be slower; with a 3 s read timeout
    # this used to be reported as "the camera did not answer" (found by the Phase 2 browser run).
    srv = FakeRtspServer(user="admin", password="right", auth_failure_pause=3.5)
    try:
        res = probe_camera("127.0.0.1", "admin", "wrong", brand="hikvision", rtsp_port=srv.port, verify=False)
        assert res["reason_code"] == "WRONG_PASSWORD"
        assert srv.failed_auth_attempts == 1
    finally:
        srv.close()


def test_no_reply_after_the_password_was_sent_stops_without_a_second_try(monkeypatch):
    import edge_core.camera_probe as camera_probe
    srv = FakeRtspServer(user="admin", password="right", auth_failure_pause=2.0)
    try:
        url = build_url("127.0.0.1", "/Streaming/Channels/101", "admin", "wrong", srv.port)
        assert classify(rtsp_request(url, timeout=0.5, auth_timeout=0.5)) == "AUTH_NO_REPLY"
        real = camera_probe.rtsp_request
        monkeypatch.setattr(camera_probe, "rtsp_request", lambda u, m, timeout: real(u, m, timeout=0.5, auth_timeout=0.5))
        before = srv.auth_attempts
        res = probe_camera("127.0.0.1", "admin", "wrong", brand="hikvision", rtsp_port=srv.port, verify=False)
        assert res["reason_code"] == "NO_REPLY_AFTER_LOGIN" and "one try" in res["fix"]
        assert srv.auth_attempts - before == 1           # the password went out once, never again
        assert [a["result"] for a in res["attempts"]] == ["AUTH_NO_REPLY"]
    finally:
        srv.close()


def test_probe_stops_after_first_wrong_password_to_avoid_lockout(rtsp):
    res = probe_camera("127.0.0.1", "admin", "guess", rtsp_port=rtsp.port, verify=False)
    assert res["ok"] is False and res["reason_code"] == "WRONG_PASSWORD"
    assert rtsp.failed_auth_attempts == 1
    assert "lock" in res["fix"]


def test_probe_never_sends_credentials_it_was_not_given(rtsp):
    res = probe_camera("127.0.0.1", rtsp_port=rtsp.port, verify=False)
    assert res["reason_code"] == "PASSWORD_REQUIRED"
    assert rtsp.auth_attempts == 0
    assert not any("Authorization" in r for r in rtsp.requests)


def test_probe_unknown_path_and_unreachable():
    srv = FakeRtspServer(user="admin", password="x", paths=("/very/custom/path",))
    try:
        res = probe_camera("127.0.0.1", "admin", "x", rtsp_port=srv.port, verify=False)
        assert res["reason_code"] == "UNKNOWN_STREAM_PATH"
        assert len([a for a in res["attempts"] if a["method"] == "rtsp"]) <= 14
        custom = probe_camera("127.0.0.1", "admin", "x", rtsp_port=srv.port, custom_path="/very/custom/path", verify=False)
        assert custom["ok"] and custom["path_source"] == "custom"
    finally:
        srv.close()
    dead = probe_camera("127.0.0.1", "admin", "x", rtsp_port=_free_port(), verify=False)
    assert dead["reason_code"] == "UNREACHABLE"


# --- ONVIF ---------------------------------------------------------------------------

def test_onvif_resolves_stream_uri_with_ws_security_digest(rtsp):
    cam = FakeOnvifCamera("admin", "p@ss:w#rd/1", rtsp_port=rtsp.port)
    try:
        res = resolve_stream(cam.xaddr, "admin", "p@ss:w#rd/1", stream="main")
        assert res["device"]["Manufacturer"] == "HIKVISION"
        assert res["profile"]["token"] == "Profile_1"
        # camera reported a NAT/internal IP; we keep the host we reached
        assert res["rtsp_uri"] == f"rtsp://127.0.0.1:{rtsp.port}/Streaming/Channels/101"
        assert resolve_stream(cam.xaddr, "admin", "p@ss:w#rd/1", stream="sub")["profile"]["token"] == "Profile_2"
        with pytest.raises(OnvifError) as exc:
            resolve_stream(cam.xaddr, "admin", "bad")
        assert exc.value.code == "AUTH_FAILED"
    finally:
        cam.close()


def test_probe_prefers_onvif_and_wrong_onvif_password_sends_no_rtsp_logins(rtsp):
    cam = FakeOnvifCamera("admin", "p@ss:w#rd/1", rtsp_port=rtsp.port)
    try:
        ok = probe_camera("127.0.0.1", "admin", "p@ss:w#rd/1", onvif_xaddrs=[cam.xaddr], verify=False)
        assert ok["ok"] and ok["path_source"] == "onvif" and ok["brand"] == "HIKVISION"
        before = rtsp.auth_attempts
        bad = probe_camera("127.0.0.1", "admin", "bad", onvif_xaddrs=[cam.xaddr], verify=False)
        assert bad["reason_code"] == "WRONG_PASSWORD"
        assert rtsp.auth_attempts == before
    finally:
        cam.close()


# --- discovery parsing ---------------------------------------------------------------

PROBE_MATCH = """<?xml version="1.0"?><SOAP-ENV:Envelope><SOAP-ENV:Body><d:ProbeMatches><d:ProbeMatch>
<wsadis:EndpointReference><wsadis:Address>urn:uuid:4419b6aa-0001-0002-0003-4419b6aabbcc</wsadis:Address></wsadis:EndpointReference>
<d:Types>dn:NetworkVideoTransmitter</d:Types>
<d:Scopes>onvif://www.onvif.org/type/video_encoder onvif://www.onvif.org/name/HIKVISION%20DS-2CD1023 onvif://www.onvif.org/hardware/DS-2CD1023G0-I onvif://www.onvif.org/location/city/hangzhou</d:Scopes>
<d:XAddrs>http://192.168.1.64/onvif/device_service http://[fe80::1]/onvif/device_service</d:XAddrs>
</d:ProbeMatch></d:ProbeMatches></SOAP-ENV:Body></SOAP-ENV:Envelope>"""


def test_parse_ws_discovery_probe_match():
    info = parse_probe_match(PROBE_MATCH)
    assert info["onvif_id"] == "urn:uuid:4419b6aa-0001-0002-0003-4419b6aabbcc"
    assert info["xaddrs"][0] == "http://192.168.1.64/onvif/device_service"
    assert info["scope_name"] == "HIKVISION DS-2CD1023"
    assert info["scope_hardware"] == "DS-2CD1023G0-I"


def test_parse_arp_windows_and_linux_and_refind_by_mac():
    win = """Interface: 192.168.1.5 --- 0x7
  Internet Address      Physical Address      Type
  192.168.1.1           a0-b1-c2-d3-e4-f5     dynamic
  192.168.1.64          44-19-b6-11-22-33     dynamic
  192.168.1.255         ff-ff-ff-ff-ff-ff     static
  224.0.0.22            01-00-5e-00-00-16     static"""
    linux = "192.168.1.77 dev eth0 lladdr 44:19:b6:11:22:33 REACHABLE"
    w = parse_arp_output(win)
    assert w == {"192.168.1.1": "a0:b1:c2:d3:e4:f5", "192.168.1.64": "44:19:b6:11:22:33"}
    assert parse_arp_output(linux) == {"192.168.1.77": "44:19:b6:11:22:33"}
    devices = [{"ip": "192.168.1.77", "mac": "44:19:b6:11:22:33", "onvif_id": None}]
    assert find_device(devices, mac="44-19-B6-11-22-33")["ip"] == "192.168.1.77"
    assert find_device(devices, mac="00:00:00:00:00:01") is None


# --- camera health ---------------------------------------------------------------

def _scene(shift: int = 0) -> np.ndarray:
    rng = np.random.default_rng(7)  # test fixture texture only
    img = (rng.integers(60, 200, (360, 640))).astype(np.uint8)
    img = cv2.GaussianBlur(img, (0, 0), 1)
    for x in range(0, 640, 80):
        cv2.rectangle(img, (x, 100), (x + 40, 260), 230, -1)
    img = np.roll(img, shift, axis=1)
    noise = np.random.default_rng().integers(-6, 7, img.shape)  # sensor noise: real frames are never identical
    img = np.clip(img.astype(int) + noise, 0, 255).astype(np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def test_health_states_need_confirmation_and_cover_blocked_dark_blurred_moved():
    mon = CameraHealthMonitor(confirm_checks=3, history=5)
    for _ in range(5):  # builds the median reference
        assert mon.check(_scene())["state"] == "ok"
    assert mon.reference is not None
    covered = np.full((360, 640, 3), 120, np.uint8)  # paper/tape over the lens
    assert mon.check(covered)["state"] == "ok"  # one-off (person in front of lens) not reported
    mon.check(covered)
    r = mon.check(covered)
    assert r["state"] == "blocked" and r["changed"]
    for _ in range(3):
        r = mon.check(_scene())
    assert r["state"] == "ok"
    dark = (_scene() * 0.12).astype(np.uint8)
    for _ in range(3):
        r = mon.check(dark)
    assert r["state"] == "dark"
    blurred = cv2.GaussianBlur(_scene(), (0, 0), 12)
    for _ in range(3):
        r = mon.check(blurred)
    assert r["state"] == "blurred"
    for _ in range(5):
        mon.check(_scene())
    # a large object passing in 2 of 5 checks does not count as "moved"
    person = _scene().copy()
    cv2.rectangle(person, (100, 0), (420, 360), (30, 30, 30), -1)
    for f in (person, _scene(), person, _scene(), _scene()):
        r = mon.check(f)
    assert r["state"] == "ok"
    moved = np.roll(cv2.flip(_scene(), -1), 37, axis=0)
    for _ in range(8):
        r = mon.check(moved)
    assert r["state"] == "moved"
    assert "moved" in r["fix"]
    assert mon.check(None)["state"] == "offline"
    assert mon.check(moved)["state"] == "ok"  # leaves offline as soon as video returns

    frozen_mon = CameraHealthMonitor(confirm_checks=3)
    same = _scene()
    states = [frozen_mon.check(same.copy())["state"] for _ in range(7)]
    assert states[-1] == "frozen"
    quiet = [frozen_mon.check(_scene())["raw_state"] for _ in range(4)]  # static scene + sensor noise
    assert "frozen" not in quiet


def _noisy(img: np.ndarray) -> np.ndarray:
    noise = np.random.default_rng().integers(-6, 7, img.shape)
    return np.clip(img.astype(int) + noise, 0, 255).astype(np.uint8)


def test_health_moved_catches_a_pan_but_not_a_parked_object():
    pan = CameraHealthMonitor(confirm_checks=3, history=5)
    for _ in range(5):
        pan.check(_scene())
    for _ in range(8):  # camera knocked sideways by 10% of the frame
        r = pan.check(_scene(shift=64))
    assert r["state"] == "moved"
    assert r["metrics"]["view_check"] == "shifted"
    assert 9.0 <= r["metrics"]["shift_pct"] <= 11.0

    parked = CameraHealthMonitor(confirm_checks=3, history=5)
    for _ in range(5):
        parked.check(_scene())
    for _ in range(10):  # a van parks and fills a third of the view for minutes
        frame = _scene()
        cv2.rectangle(frame, (60, 70), (280, 360), (40, 40, 40), -1)
        r = parked.check(frame)
    assert r["state"] == "ok"
    assert r["metrics"]["view_check"] == "same"


def test_health_does_not_report_moved_on_a_low_detail_view_with_one_moving_object():
    """Regression for the 2-hour soak: the sample clip (flat background, one moving block, 10 s loop)
    checked every 30 s shows the block almost still, then drifting. The old whole-image check called
    that "moved" in 55 of 68 samples."""
    def clip_frame(i: int) -> np.ndarray:  # same look as samples/test.mp4 (gitignored), drawn here
        f = np.full((360, 640, 3), (36, 38, 35), np.uint8)
        cv2.putText(f, f"CamTrack Test Frame {i}", (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        x = (i * 20) % 640
        cv2.rectangle(f, (x, 60), (x + 40, 120), (0, 200, 120), -1)
        return f

    frames = [clip_frame(i) for i in range(150)]
    mon = CameraHealthMonitor(confirm_checks=3, history=5)
    states = []
    for idx in [10] * 5 + [12, 14, 16, 18, 20] + list(range(20, 150, 7)) + [80] * 8:
        r = mon.check(_noisy(frames[idx]))
        states.append(r["raw_state"])
    assert mon.reference is not None
    assert "moved" not in states
    assert mon.check(_noisy(frames[80]))["metrics"]["view_check"] in ("same", "low_detail")


def test_rtsp_reader_skips_interim_100_continue():
    """A camera on a real LAN answered DESCRIBE with "100 Continue" first; the final answer must win."""
    import socket as _socket

    from edge_core.rtsp_client import _recv_response

    a, b = _socket.socketpair()
    try:
        b.sendall(b"RTSP/1.0 100 Continue\r\nCSeq: 2\r\n\r\n"
                  b'RTSP/1.0 401 Unauthorized\r\nCSeq: 2\r\nWWW-Authenticate: Digest realm="cam", nonce="n1"\r\n\r\n')
        status, _, headers = _recv_response(a)
        assert status == 401 and "digest" in headers["www-authenticate"].lower()
        b.sendall(b"RTSP/1.0 100 Continue\r\nCSeq: 3\r\n\r\n")
        a.settimeout(0.5)  # nothing follows (seen on a real device): report the 1xx, the device is alive
        assert _recv_response(a)[0] == 100
        b.sendall(b"RTSP/1.0 100 Continue\r\nCSeq: 4\r\n\r\n")
        b.shutdown(_socket.SHUT_WR)  # connection closed after the 1xx
        assert _recv_response(a)[0] == 100
    finally:
        a.close()
        b.close()


def test_stream_rate_watchdog_flags_a_trickle_but_not_a_slow_camera():
    from edge_core.health import StreamRateWatchdog

    w = StreamRateWatchdog()
    normal = [45.0] + [15.0] * 6  # window 1 = buffered burst, then 6 windows to learn "normal"
    assert not any(w.update(f) for f in normal) and w.baseline == 15.0
    assert not any(w.update(f) for f in [7.5] * 10)  # night mode halving the frame rate is fine
    assert [w.update(f) for f in (0.2, 0.2, 0.2)] == [False, False, True]  # the soak's post-standby trickle

    slow_cam = StreamRateWatchdog()  # NVR sub-streams set to 1 FPS are never judged
    assert not any(slow_cam.update(f) for f in [1.0] * 7 + [0.2] * 10)


SADP_REPLY = (  # shape of a real reply from a DS-7108HGHI-K1 on a test LAN; serial number and MAC replaced
    '<?xml version="1.0" encoding="UTF-8"?><ProbeMatch><Uuid>AAAA</Uuid><Types>inquiry</Types>'
    "<DeviceType>44346</DeviceType><DeviceDescription>DS-7108HGHI-K1</DeviceDescription><DeviceSN>REDACTED</DeviceSN>"
    "<CommandPort>8000</CommandPort><HttpPort>80</HttpPort><MAC>24-b1-05-00-00-01</MAC><IPv4Address>192.168.1.2</IPv4Address>"
    "<AnalogChannelNum>8</AnalogChannelNum><DigitalChannelNum>10</DigitalChannelNum>"
    "<SoftwareVersion>V4.75.011build 240620</SoftwareVersion><Activated>true</Activated></ProbeMatch>"
)


def test_parse_sadp_reply_keeps_model_and_channels_but_not_serial():
    from edge_core.discovery import parse_sadp_reply

    d = parse_sadp_reply(SADP_REPLY)
    assert d["ip"] == "192.168.1.2" and d["model"] == "DS-7108HGHI-K1"
    assert d["analog_channels"] == 8 and d["ip_channels"] == 10 and d["activated"] is True
    assert d["mac"] == "24:b1:05:00:00:01"
    assert "REDACTED" not in str(d)  # serial number is never kept
    assert parse_sadp_reply("<Probe><Types>inquiry</Types></Probe>") is None  # our own probe echoed back


def test_discover_merges_sadp_dvr_with_brand_and_channel_hint(monkeypatch):
    import edge_core.discovery as disc

    monkeypatch.setattr(disc, "primary_ipv4", lambda: "192.168.1.29")
    monkeypatch.setattr(disc, "ws_discover", lambda timeout: [])
    monkeypatch.setattr(disc, "sadp_discover", lambda timeout, ip: [disc.parse_sadp_reply(SADP_REPLY)])
    monkeypatch.setattr(disc, "scan_rtsp_ports", lambda network: {})  # the quick scan missed the slow DVR
    monkeypatch.setattr(disc, "read_arp_table", lambda: {})
    monkeypatch.setattr(disc, "_open_ports", lambda targets, timeout, workers: {"192.168.1.2": [554]})
    monkeypatch.setattr(disc, "rtsp_request", lambda *a, **k: type("R", (), {"server": ""})())
    out = disc.discover_devices()
    (dev,) = out["devices"]
    assert dev["brand"] == "hikvision" and dev["name"] == "DS-7108HGHI-K1"
    assert dev["channels_hint"] == 8 and dev["rtsp_ports"] == [554] and "sadp" in dev["found_by"]


def _agent_module():
    import sys
    from pathlib import Path
    agent_dir = str(Path(__file__).resolve().parents[1] / "edge-agent")
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    import agent
    return agent


def test_agent_reloads_cameras_when_the_server_fingerprint_changes():
    rev = _agent_module().ConfigRevision()
    rev.note_server(None)  # older server without a fingerprint: periodic refresh only
    assert not rev.changed.is_set()
    rev.note_loaded("aaaa")
    rev.note_server("aaaa")
    assert not rev.changed.is_set()
    rev.note_server("bbbb")  # the owner added a camera
    assert rev.changed.is_set()


def test_agent_reports_status_changes_at_once_and_otherwise_every_interval():
    due = _agent_module()._heartbeat_due
    assert due({}, None, 0.0, 100.0, 30.0)  # first report after start
    assert not due({1: "offline"}, {1: "offline"}, 100.0, 110.0, 30.0)
    assert due({1: "online"}, {1: "offline"}, 100.0, 103.5, 30.0)  # camera came online: report now
    assert not due({1: "online"}, {1: "offline"}, 100.0, 101.0, 30.0)  # but not more than once every 3 s
    assert due({1: "online", 2: "offline"}, {1: "online"}, 100.0, 103.5, 30.0)  # camera added
    assert due({}, {1: "online"}, 100.0, 103.5, 30.0)  # camera removed
    assert due({1: "online"}, {1: "online"}, 100.0, 130.0, 30.0)  # on schedule
