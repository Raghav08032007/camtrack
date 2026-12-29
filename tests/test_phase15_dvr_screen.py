"""Old DVRs over HDMI: several cameras cut from one USB picture. A simulated capture stick, not real hardware."""

import time

import numpy as np
import pytest

from edge_core import usb_camera as uc
from edge_core.camera_probe import probe_usb
from edge_core.stream import validate_rtsp_url
from tests.fixtures.fake_usb import FakeStick, corner_cell
from tests.test_phase1_onboarding_api import _paired


@pytest.fixture()
def stick(monkeypatch):
    FakeStick.in_use, FakeStick.opens, FakeStick.unplugged = False, 0, False
    monkeypatch.setattr(uc, "_open_device", FakeStick)
    monkeypatch.setattr(uc, "LINGER_S", 0.3)
    yield FakeStick
    end = time.monotonic() + 5
    while uc._devices and time.monotonic() < end:
        time.sleep(0.05)
    assert not uc._devices and not FakeStick.in_use  # nothing keeps the stick open


@pytest.mark.parametrize("url,parsed", [
    ("usb://0", (0, 1, 1)), ("usb://", (0, 1, 1)), ("usb://3/2x2/4", (3, 2, 4)), ("usb://0/4x4/16", (0, 4, 16)),
    ("usb://0/2x2/5", None), ("usb://0/2x2/0", None), ("usb://0/2x3/1", None), ("usb://0/5x5/1", None), ("usb://x", None),
    ("usb://0/../../etc", None), ("rtsp://0", None),
])
def test_usb_addresses(url, parsed):
    assert uc.parse_usb_url(url) == parsed
    if parsed:
        assert uc.parse_usb_url(uc.usb_url(*parsed)) == parsed
    if url.startswith("usb"):
        assert validate_rtsp_url(url)[0] is (parsed is not None)
        assert validate_rtsp_url(url, allow_private_ips=False)[0] is False


@pytest.mark.parametrize("side", uc.GRIDS)
def test_cells_cover_the_whole_picture_once(side):
    frame = np.arange(1080 * 1920, dtype=np.int64).reshape(1080, 1920)
    seen = np.concatenate([uc.crop_cell(frame, side, c).ravel() for c in range(1, side * side + 1)])
    assert len(seen) == frame.size and len(np.unique(seen)) == frame.size
    assert uc.crop_cell(frame, side, 2)[0, 0] == 1920 // side  # the second cell is to the right, not below


def test_cameras_share_one_open_stick_and_each_sees_its_own_full_size_picture(stick):
    views = [uc.UsbView(uc.usb_url(0, 2, c)) for c in (1, 2, 3)]
    try:
        for _ in range(3):
            for cell, view in enumerate(views, 1):
                ok, frame = view.read()
                assert ok and frame.shape == (540, 960, 3) and corner_cell(frame) == cell
                assert frame.flags.owndata  # its own copy: drawing or blurring on it cannot reach another camera
        assert stick.opens == 1
        views[0].release()
        views[0].release()  # a second release must not take the stick from the others
        assert views[1].read()[0] and views[2].read()[0]
    finally:
        for v in views:
            v.release()


def test_each_read_is_a_new_picture(stick):
    view = uc.UsbView("usb://0/2x2/1")
    a, b = view.read()[1], view.read()[1]
    view.release()
    assert not np.array_equal(a, b)


def test_a_grid_camera_added_beside_a_plain_one_never_gets_a_small_picture(stick):
    plain = uc.UsbView("usb://0")
    assert plain.read()[1].shape == (480, 640, 3)
    grid = uc.UsbView("usb://0/2x2/2")
    assert grid.read()[1].shape == (540, 960, 3)
    plain.release()
    grid.release()


def test_unplugging_ends_every_view_and_plugging_back_works(stick):
    views = [uc.UsbView(uc.usb_url(0, 2, c)) for c in (1, 2)]
    assert all(v.read()[0] for v in views)
    stick.unplugged = True
    started = time.monotonic()
    while views[0].read()[0]:
        pass
    assert not views[1].read()[0] and time.monotonic() - started < 3
    for v in views:
        v.release()
    assert not uc.UsbView("usb://0/2x2/1").isOpened()
    stick.unplugged = False
    again = uc.UsbView("usb://0/2x2/2")
    assert corner_cell(again.read()[1]) == 2
    again.release()


def test_checking_a_screen_opens_the_stick_once_and_leaves_out_the_blank_part(stick):
    results = [probe_usb(0, 2, c) for c in (1, 2, 3, 4)]
    assert [r["ok"] for r in results] == [True, True, True, False] and results[3]["reason_code"] == "EMPTY_CELL"
    assert results[2]["rtsp_url"] == "usb://0/2x2/3" and results[2]["verification"]["resolution"] == "960x540"
    assert stick.opens == 1
    assert probe_usb(5)["reason_code"] == "USB_NOT_FOUND"


def test_the_api_accepts_only_real_grid_positions(client):
    h, _, agent_id, ak = _paired(client, "screen@example.com")
    client.post("/api/edge/heartbeat", headers=ak, json={"cameras": []})

    def send(**p):
        return client.post(f"/api/edge-agents/{agent_id}/commands", headers=h, json={"kind": "probe", "payload": p}).status_code

    assert send(usb_index=0) == 202 and send(usb_index=0, grid=4, cell=16) == 202
    for bad in ({"grid": 5, "cell": 1}, {"grid": 2, "cell": 5}, {"grid": 2, "cell": -1}, {"grid": "x"}, {"grid": [2]}):
        assert send(usb_index=0, **bad) == 400
