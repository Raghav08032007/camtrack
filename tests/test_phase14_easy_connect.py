"""Connecting any brand more easily: every camera of a recorder over ONVIF, pasted RTSP links, passwords hidden in
stream paths, and links through the API. Fake devices only: these do NOT prove real-camera support."""

import json

import pytest

from edge_core import onvif_client
from edge_core.camera_probe import probe_camera, probe_link
from edge_core.crypto import mask_rtsp_url
from edge_core.onvif_client import OnvifError, camera_groups, find_service, resolve_stream
from edge_core.rtsp_library import parse_stream_link
from tests.fixtures.fake_devices import FakeOnvifCamera, FakeRtspServer
from tests.test_phase1_onboarding_api import _paired

PW = "p@ss:w#rd/1"
XM = "/user=admin&password=Hidden9&channel={}&stream=0.sdp"  # the path style of many unbranded DVRs


@pytest.fixture()
def recorder():
    """An unlisted brand with three cameras whose stream paths CamTrack does not know."""
    paths = tuple(f"/odd/brand/cam{n}" for n in (1, 2, 3))
    rtsp = FakeRtspServer("admin", PW, paths=paths + tuple(f"{p}/sub" for p in paths), server_header="NoName")
    cam = FakeOnvifCamera("admin", PW, rtsp_port=rtsp.port, manufacturer="NoName", recorder_paths=paths)
    yield rtsp, cam
    cam.close()
    rtsp.close()


# --- ONVIF on recorders ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("channel", [1, 2, 3])
@pytest.mark.parametrize("stream,suffix", [("main", ""), ("sub", "/sub")])
def test_each_camera_of_an_unknown_recorder_gets_its_own_stream(recorder, channel, stream, suffix):
    _, cam = recorder
    res = probe_camera("127.0.0.1", "admin", PW, onvif_xaddrs=[cam.xaddr], channel=channel, stream=stream, verify=False)
    assert res["ok"] and res["path"] == f"/odd/brand/cam{channel}{suffix}"
    assert res["onvif_cameras"] == 3 and res["path_source"] == "onvif"


def test_a_channel_the_recorder_does_not_list_is_not_replaced_by_another_camera(recorder):
    _, cam = recorder
    with pytest.raises(OnvifError) as exc:
        resolve_stream(cam.xaddr, "admin", PW, channel=4)
    assert exc.value.code == "NO_CHANNEL"
    res = probe_camera("127.0.0.1", "admin", PW, onvif_xaddrs=[cam.xaddr], rtsp_port=recorder[0].port, channel=4, verify=False)
    assert not res["ok"] and res["reason_code"] == "UNKNOWN_STREAM_PATH"


def test_profiles_without_a_source_count_as_one_camera():
    assert len(camera_groups([{"token": "a"}, {"token": "b", "source": ""}])) == 1
    mixed = [{"token": "x", "source": ""}, {"token": "a", "source": "1"}, {"token": "b", "source": "2"}, {"token": "c", "source": "1"}]
    assert [[p["token"] for p in g] for g in camera_groups(mixed)] == [["a", "c"], ["b"]]


def test_a_device_that_did_not_announce_onvif_is_asked_only_after_its_login_worked(recorder, monkeypatch):
    rtsp, cam = recorder
    monkeypatch.setattr(onvif_client, "SERVICE_PORTS", (rtsp.port, cam.port))  # one port that is not ONVIF, one that is
    assert find_service("127.0.0.1") == cam.xaddr
    cam.calls.clear()
    wrong = probe_camera("127.0.0.1", "admin", "wrong", rtsp_port=rtsp.port, verify=False)
    assert wrong["reason_code"] == "WRONG_PASSWORD" and cam.calls == [] and rtsp.failed_auth_attempts == 1
    res = probe_camera("127.0.0.1", "admin", PW, rtsp_port=rtsp.port, channel=2, verify=False)
    assert res["ok"] and res["path"] == "/odd/brand/cam2" and res["onvif_cameras"] == 3 and res["brand"] == "NoName"


def test_a_separate_onvif_login_is_tried_once_and_not_called_a_wrong_password(recorder, monkeypatch):
    rtsp, cam = recorder
    cam.password = "another"
    monkeypatch.setattr(onvif_client, "SERVICE_PORTS", (cam.port,))
    res = probe_camera("127.0.0.1", "admin", PW, rtsp_port=rtsp.port, verify=False)
    assert res["reason_code"] == "UNKNOWN_STREAM_PATH"
    assert cam.calls.count("GetDeviceInformation") == 1 and "GetProfiles" not in cam.calls


# --- pasted links ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("link,expected", [
    ("rtsp://192.168.1.20:554/stream1", ("192.168.1.20", 554, "/stream1", "", "")),
    ("  RTSP://192.168.1.20/a?channel=1&subtype=0 ", ("192.168.1.20", 554, "/a?channel=1&subtype=0", "", "")),
    ("rtsp://admin:p%40ss@10.0.0.5:8554/x", ("10.0.0.5", 8554, "/x", "admin", "p@ss")),
    ("rtsp://admin:p@ss:w#rd/1@10.0.0.5/x", ("10.0.0.5", 554, "/x", "admin", PW)),  # pasted without encoding
    ("rtsp://admin@10.0.0.5", ("10.0.0.5", 554, "/", "admin", "")),
])
def test_links_are_read_as_pasted(link, expected):
    p = parse_stream_link(link)
    assert (p["ip"], p["port"], p["path"], p["username"], p["password"]) == expected


@pytest.mark.parametrize("link", ["", "192.168.1.20", "http://192.168.1.20/x", "rtsp://camera.example.com/x", "rtsp://192.168.1.20:99999/x",
                                  "rtsp://192.168.1.20/a b", "rtsp://192.168.1.20/x\r\nInjected: 1", "file:///etc/passwd", None, 5])
def test_unusable_links_are_refused(link):
    assert parse_stream_link(link) is None


def test_link_opens_exactly_that_stream_or_nothing():
    srv = FakeRtspServer("admin", PW, paths=("/Streaming/Channels/101", "/mine"))
    try:
        base = f"rtsp://admin:{PW}@127.0.0.1:{srv.port}"
        assert probe_link(f"{base}/mine", verify=False)["path"] == "/mine"
        missing = probe_link(f"{base}/typo", verify=False)  # another working stream exists; it must not be used instead
        assert missing["reason_code"] == "LINK_NOT_FOUND" and len(missing["attempts"]) == 1
        typed = probe_link(f"rtsp://old:login@127.0.0.1:{srv.port}/mine", "admin", PW, verify=False)
        assert typed["ok"] and srv.failed_auth_attempts == 0  # the typed login replaced the one in the link
        assert probe_link(f"rtsp://127.0.0.1:{srv.port}/mine", verify=False)["reason_code"] == "PASSWORD_REQUIRED"
        assert probe_link(f"rtsp://admin:no@127.0.0.1:{srv.port}/mine", verify=False)["reason_code"] == "WRONG_PASSWORD"
        assert srv.failed_auth_attempts == 1
    finally:
        srv.close()


# --- passwords inside stream paths -------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["rtsp://10.0.0.5:554" + XM.format(1), "rtsp://a:b@10.0.0.5" + XM.format(1),
                                 "rtsp://10.0.0.5/user=admin_password=Hidden9_channel=1_stream=0.sdp?real_stream",
                                 "rtsp://10.0.0.5/live?user=admin&pwd=Hidden9"])
def test_a_password_inside_the_path_is_masked(url):
    masked = mask_rtsp_url(url)
    assert "Hidden9" not in masked and "****" in masked
    assert ("channel=1" in masked) == ("channel=1" in url)


def test_a_probe_reports_no_password_from_the_path_but_keeps_the_working_url():
    paths = (XM.format(1),)
    srv = FakeRtspServer(user="", password="", paths=paths + (paths[0] + "/sub",))
    cam = FakeOnvifCamera("admin", PW, rtsp_port=srv.port, recorder_paths=paths)
    try:
        res = probe_camera("127.0.0.1", "admin", PW, onvif_xaddrs=[cam.xaddr], verify=False)
        assert res["ok"] and "Hidden9" in res.pop("rtsp_url")
        assert "Hidden9" not in json.dumps(res)
    finally:
        cam.close()
        srv.close()


# --- the API -----------------------------------------------------------------------------------------------------

def test_link_through_the_api_checks_the_address_that_will_be_opened(client):
    h, _, agent_id, ak = _paired(client, "link@example.com")
    client.post("/api/edge/heartbeat", headers=ak, json={"cameras": []})
    url = f"/api/edge-agents/{agent_id}/commands"

    def send(**payload):
        return client.post(url, headers=h, json={"kind": "probe", "payload": payload})

    assert send(stream_url="rtsp://8.8.8.8/x").status_code == 400
    assert send(stream_url="rtsp://8.8.8.8/x", ip="192.168.1.5").status_code == 400  # a harmless ip cannot hide it
    assert send(stream_url="http://192.168.1.5/x").status_code == 400
    res = send(stream_url="rtsp://admin:Sup3r@192.168.1.5/x")
    assert res.status_code == 202 and "Sup3r" not in res.get_data(as_text=True)
    sent = client.get("/api/edge/commands", headers=ak).get_json()["commands"][0]["payload"]
    assert sent == {"stream_url": "rtsp://admin:Sup3r@192.168.1.5/x", "ip": "192.168.1.5"}


def test_installer_button_address_comes_from_the_server_settings(client, app):
    h, *_ = _paired(client, "installer@example.com")
    assert client.get("/api/rtsp-library", headers=h).get_json()["windows_installer_url"] is None
    app.config["WINDOWS_INSTALLER_URL"] = "https://files.example.com/CamTrackSetup.exe"
    assert client.get("/api/rtsp-library", headers=h).get_json()["windows_installer_url"].endswith("CamTrackSetup.exe")
