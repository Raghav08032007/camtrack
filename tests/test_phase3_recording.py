"""Phase 3: continuous recording on the edge PC, with retention and disk-full eviction, and footage export.

Footage stays on the site's PC; the owner pulls the minutes they want to watch from the timeline, and
those are kept on the server for 24 hours only.
"""

import io
import sys
import time
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, EdgeCommand
from edge_core.crypto import encrypt_secret
from tests.test_phase2_live_run import _paired_camera

EDGE_DIR = Path(__file__).resolve().parents[1] / "edge-agent"
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))

from agent import export_recording  # noqa: E402
from recorder import CameraRecorder, RecordingStore  # noqa: E402

Usage = namedtuple("Usage", "total used free")
GB = 1024 ** 3


def _touch(store, cam, start, seconds, size=1000, real=False):
    """A finished segment: placeholder bytes, or (real=True) a small decodable WebM, which exported footage needs
    since Phase 12 blurs faces in it on the shop PC before sending."""
    part = store.part_path(cam, start)
    if real:
        from buffer import encode_clip

        frames = [np.full((120, 160, 3), 40 + 10 * i, np.uint8) for i in range(6)]
        part.write_bytes(encode_clip(frames, fps=3.0, fmt="webm")[0])
    else:
        part.write_bytes(b"\x1aE\xdf\xa3" + b"v" * (size - 4))
    return store.finalize(part, start, start + timedelta(seconds=seconds))


def test_segments_are_named_by_time_and_merged_into_ranges(tmp_path):
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    t = datetime(2026, 12, 24, 10, 0, 0)
    _touch(store, 3, t, 60)
    _touch(store, 3, t + timedelta(seconds=61), 60)          # 1 s gap: same range
    _touch(store, 3, t + timedelta(minutes=10), 60)          # camera was off: new range
    _touch(store, 4, t, 30)
    segs = store.segments(3)
    assert [s.path.name for s in segs] == ["100000-100100.webm", "100101-100201.webm", "101000-101100.webm"]
    assert store.ranges(3) == [["2026-12-24T10:00:00Z", "2026-12-24T10:02:01Z"],
                               ["2026-12-24T10:10:00Z", "2026-12-24T10:11:00Z"]]
    rep = store.report([3, 4], now=t + timedelta(hours=1))
    assert rep["3"]["oldest"] == "2026-12-24T10:00:00Z" and rep["3"]["bytes"] == 3000 and len(rep["4"]["ranges"]) == 1
    assert [s.path.name for s in store.overlapping(3, t + timedelta(seconds=90), t + timedelta(seconds=100))] == \
        ["100101-100201.webm"]


def test_retention_then_quota_evicts_oldest_first_across_cameras(tmp_path):
    store = RecordingStore(tmp_path, retention_days=1, max_gb=2500 / GB, min_free_gb=0,
                           disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    now = datetime(2026, 12, 24, 12, 0, 0)
    _touch(store, 1, now - timedelta(days=2), 60)            # expired
    _touch(store, 1, now - timedelta(hours=3), 60)           # oldest kept -> evicted for quota
    _touch(store, 2, now - timedelta(hours=2), 60)
    _touch(store, 1, now - timedelta(hours=1), 60)
    res = store.enforce(now=now)
    assert res["expired"] == 1 and res["over_quota"] == 1 and res["freed_bytes"] == 2000
    assert [(s.camera_id, s.start.hour) for s in store.segments()] == [(2, 10), (1, 11)]
    assert not (tmp_path / "cam_1" / (now - timedelta(days=2)).strftime("%Y-%m-%d")).exists()  # empty day folder removed


def test_low_disk_space_evicts_until_the_floor_is_back(tmp_path):
    free = {"bytes": int(0.5 * GB)}
    store = RecordingStore(tmp_path, max_gb=100, min_free_gb=1,
                           disk_usage=lambda p: Usage(100 * GB, 0, free["bytes"]))
    t = datetime(2026, 12, 24, 9, 0, 0)
    for i in range(3):
        _touch(store, 1, t + timedelta(minutes=i), 60)
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):  # each deleted segment gives back 0.3 GB on this fake disk
        free["bytes"] += int(0.3 * GB)
        return real_unlink(self, missing_ok=missing_ok)

    Path.unlink = unlink
    try:
        res = store.enforce(now=t + timedelta(minutes=5))
    finally:
        Path.unlink = real_unlink
    assert res["low_disk"] == 2 and len(store.segments()) == 1  # 0.5 -> 0.8 -> 1.1 GB free


def test_a_segment_cut_off_by_a_power_cut_is_kept(tmp_path):
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    part = store.part_path(5, datetime(2026, 12, 24, 8, 30, 0))
    part.write_bytes(b"\x1aE\xdf\xa3partial")
    assert store.recover_parts() == 1
    (seg,) = store.segments(5)
    assert seg.start == datetime(2026, 12, 24, 8, 30, 0) and seg.end >= seg.start


def test_recorder_writes_wall_clock_segments_that_play_back(tmp_path):
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    t0 = datetime(2026, 12, 24, 7, 0, 0, tzinfo=timezone.utc).timestamp()
    rec = CameraRecorder(store, 9, fps=5, segment_seconds=10, max_width=320, clock=lambda: t0 + 25)
    # The camera loop delivers only 2.5 frames a second here (slow PC); the recorder repeats frames so
    # each segment still plays for as long as it covered.
    for i in range(63):
        rec.feed(np.full((480, 640, 3), (i * 4) % 250, np.uint8), t0 + i * 0.4)
        while rec._q.qsize() > 4:  # frames arrive in real time on a camera; here we wait for the encoder
            time.sleep(0.005)
    rec.stop()
    segs = store.segments(9)
    assert [s.path.name for s in segs] == ["070000-070010.webm", "070010-070020.webm", "070020-070025.webm"]
    cap = cv2.VideoCapture(str(segs[0].path))
    n, w = 0, None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        n, w = n + 1, frame.shape[1]
    cap.release()
    assert 48 <= n <= 52 and w == 320  # ~10 s at 5 frames a second, scaled down
    assert segs[0].path.read_bytes()[:4] == b"\x1aE\xdf\xa3"  # WebM
    assert rec.frames_dropped == 0 and rec.status == "stopped"


def test_an_outage_is_never_listed_as_recorded(tmp_path):
    # Found in the Phase 3 soak: the open segment was closed by the next picture after an outage (and after the
    # PC slept for 35 minutes), so the timeline showed the whole gap as recorded.
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    t0 = datetime(2026, 12, 24, 7, 0, 0, tzinfo=timezone.utc).timestamp()
    rec = CameraRecorder(store, 4, fps=5, segment_seconds=60, max_width=320, clock=lambda: t0 + 100)
    stamps = [t0 + i * 0.2 for i in range(25)] + [t0 + 40 + i * 0.2 for i in range(25)]  # 35 s with no picture
    for ts in stamps:
        rec.feed(np.full((180, 320, 3), 90, np.uint8), ts)
        while rec._q.qsize() > 4:
            time.sleep(0.005)
    rec.stop()
    assert [s.path.name for s in store.segments(4)] == ["070000-070005.webm", "070040-070045.webm"]
    ranges = store.ranges(4)
    assert len(ranges) == 2 and ranges[0][1].startswith("2026-12-24T07:00:05")


def test_a_silent_camera_gets_its_segment_finished_without_waiting_for_the_next_picture(tmp_path):
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    t0 = datetime(2026, 12, 24, 8, 0, 0, tzinfo=timezone.utc).timestamp()
    rec = CameraRecorder(store, 5, fps=5, segment_seconds=60, max_width=320, gap_split_s=0.5)
    for i in range(10):
        rec.feed(np.full((180, 320, 3), 60, np.uint8), t0 + i * 0.2)
    deadline = time.monotonic() + 5
    while not store.segments(5) and time.monotonic() < deadline:
        time.sleep(0.1)  # nothing more arrives: the camera went silent
    try:
        assert [s.path.name for s in store.segments(5)] == ["080000-080002.webm"]
        assert not list(tmp_path.glob("cam_5/*/*.part.webm"))
    finally:
        rec.stop()


def test_recorder_stops_writing_when_the_disk_is_full(tmp_path):
    store = RecordingStore(tmp_path, min_free_gb=5, disk_usage=lambda p: Usage(100 * GB, 99 * GB, 1 * GB))
    rec = CameraRecorder(store, 2, fps=5, segment_seconds=10)
    for i in range(5):
        rec.feed(np.zeros((120, 160, 3), np.uint8), 1_000_000 + i * 0.2)
    rec.stop()
    assert rec.status == "disk_full" and store.segments() == []
    assert rec.frames_dropped == 5


# ---------- server side ----------

def test_owner_turns_recording_on_and_the_agent_hears_about_it(client, app):
    h, cam, agent, key = _paired_camera(client, "rec-switch@example.com")
    cam.edge_agent_id = agent.id
    cam.rtsp_url_encrypted = encrypt_secret("rtsp://viewer:secret@192.168.1.64:554/1", app.config["FERNET_KEY"])
    db.session.commit()
    before = client.get("/api/edge/config", headers=key).get_json()
    assert before["cameras"][0]["recording_enabled"] is False
    assert before["recording_policy"] == {"retention_days": 30, "max_gb": 50.0}
    res = client.put(f"/api/cameras/{cam.id}/recording", headers=h, json={"enabled": True})
    assert res.status_code == 200 and res.get_json()["recording_enabled"] is True
    after = client.get("/api/edge/config", headers=key).get_json()
    assert after["cameras"][0]["recording_enabled"] is True and after["config_rev"] != before["config_rev"]
    assert AuditLog.query.filter_by(action="SET_RECORDING").count() == 1
    assert client.put(f"/api/cameras/{cam.id}/recording", headers=h, json={"enabled": "yes"}).status_code == 400
    # A camera added by URL at the same site is run by that site's box, so it can record too...
    same_site = Camera(organization_id=cam.organization_id, site_id=cam.site_id, name="Typed URL",
                       rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@10.0.0.8/")
    db.session.add(same_site)
    db.session.commit()
    assert client.put(f"/api/cameras/{same_site.id}/recording", headers=h, json={"enabled": True}).status_code == 200
    # ...but a camera at a site with no CamTrack box cannot record on site.
    other_site = client.post("/api/sites", headers=h, json={"name": "Warehouse"}).get_json()
    lone = Camera(organization_id=cam.organization_id, site_id=other_site["id"], name="Lone", rtsp_url_encrypted="x",
                  rtsp_url_masked="rtsp://***@10.0.0.9/")
    db.session.add(lone)
    db.session.commit()
    assert client.put(f"/api/cameras/{lone.id}/recording", headers=h, json={"enabled": True}).status_code == 409


def test_recorded_ranges_reach_the_timeline(client, app):
    h, cam, agent, key = _paired_camera(client, "rec-ranges@example.com")
    rep = {str(cam.id): {"ranges": [["2026-12-22T09:00:00Z", "2026-12-22T11:30:00Z"]],
                         "oldest": "2026-12-22T09:00:00Z", "bytes": 123456, "status": "recording"},
           "999999": {"ranges": [["2026-12-22T09:00:00Z", "2026-12-22T10:00:00Z"]], "bytes": 1}}  # not its camera
    assert client.post("/api/edge/heartbeat", headers=key, json={"recordings": rep, "cameras": []}).status_code == 200
    tl = client.get("/api/events/timeline?start=2026-12-22T00:00:00Z&end=2026-12-23T00:00:00Z", headers=h).get_json()
    rec = tl["cameras"][0]["recording"]
    assert rec["status"] == "reported" and rec["ranges"] == [{"start": "2026-12-22T09:00:00Z", "end": "2026-12-22T11:30:00Z"}]
    assert rec["bytes"] == 123456


def _export_setup(client, email):
    h, cam, agent, key = _paired_camera(client, email)
    cam.edge_agent_id = agent.id
    cam.recording_enabled = True
    db.session.commit()
    client.get("/api/edge/commands", headers=key)  # agent online
    return h, cam, agent, key


def test_footage_export_end_to_end(client, app, tmp_path):
    h, cam, agent, key = _export_setup(client, "export@example.com")
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    t = datetime(2026, 12, 24, 6, 0, 0)
    for i in range(4):
        _touch(store, cam.id, t + timedelta(minutes=i), 60, real=True)
    start, end = t + timedelta(seconds=90), t + timedelta(seconds=150)
    res = client.post(f"/api/edge-agents/{agent.id}/commands", headers=h, json={
        "kind": "export_recording",
        "payload": {"camera_id": cam.id, "start": start.isoformat() + "Z", "end": end.isoformat() + "Z"}})
    assert res.status_code == 202, res.get_json()
    cmd_id = res.get_json()["id"]
    picked = client.get("/api/edge/commands", headers=key).get_json()["commands"]
    assert picked[0]["kind"] == "export_recording" and picked[0]["payload"]["camera_id"] == cam.id
    assert picked[0]["payload"]["blur"] is True  # Phase 12: the shop's face-blur setting (on by default) goes along

    class _R:
        def __init__(self, r):
            self.status_code = r.status_code

    def post(url, headers, timeout, data, files):
        body = dict(data)
        name, raw, mime = files["segment"]
        body["segment"] = (io.BytesIO(raw), name, mime)
        return _R(client.post(url.replace("http://srv", ""), headers=headers, data=body,
                              content_type="multipart/form-data"))

    result = export_recording(store, picked[0]["payload"], cmd_id, "http://srv", key, post=post)
    assert result == {"ok": True, "segments_sent": 2, "segments_found": 2,  # 06:01 and 06:02 cover 06:01:30-06:02:30
                      "faces_blurred": True}
    client.post(f"/api/edge/commands/{cmd_id}/result", headers=key, json={"ok": True, "result": result})
    done = client.get(f"/api/edge-agents/{agent.id}/commands/{cmd_id}", headers=h).get_json()
    assert done["status"] == "done" and [s["start"][11:19] for s in done["result"]["segments"]] == ["06:01:00", "06:02:00"]
    media = client.get(done["result"]["segments"][0]["url"], headers=h)
    assert media.status_code == 200 and media.data[:4] == b"\x1aE\xdf\xa3"
    assert AuditLog.query.filter_by(action="EXPORT_RECORDING").count() == 1


def test_the_segment_still_being_written_is_not_sent_while_it_is_empty(tmp_path):
    # Found in the Phase 3 browser run: the encoder writes in 1 MB blocks, so the minute being recorded is an empty
    # file on disk; sending it was refused by the server ("Send a WebM or MP4 segment").
    store = RecordingStore(tmp_path, disk_usage=lambda p: Usage(100 * GB, 0, 100 * GB))
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    _touch(store, 3, now - timedelta(seconds=90), 60, real=True)
    store.part_path(3, now - timedelta(seconds=30)).write_bytes(b"")  # being written, nothing flushed yet
    sent = []

    class _R:
        status_code = 201

    def post(url, headers, timeout, data, files):
        sent.append(files["segment"][0])
        return _R()

    payload = {"camera_id": 3, "start": (now - timedelta(seconds=80)).isoformat() + "Z",
               "end": (now - timedelta(seconds=5)).isoformat() + "Z"}
    result = export_recording(store, payload, 1, "http://srv", {}, post=post)
    assert result == {"ok": True, "segments_sent": 1, "segments_found": 2, "segments_still_recording": 1,
                      "faces_blurred": True}
    assert len(sent) == 1 and ".part" not in sent[0]
    only_part = {"camera_id": 3, "start": (now - timedelta(seconds=20)).isoformat() + "Z",
                 "end": (now - timedelta(seconds=5)).isoformat() + "Z"}
    result = export_recording(store, only_part, 2, "http://srv", {}, post=post)
    assert result["ok"] is False and result["reason_code"] == "STILL_RECORDING"


def test_footage_uploads_are_checked(client, app):
    h, cam, agent, key = _export_setup(client, "export-check@example.com")
    other_h, other_cam, other_agent, other_key = _export_setup(client, "export-other@example.com")
    t = datetime(2026, 12, 24, 6, 0, 0)
    cmd = client.post(f"/api/edge-agents/{agent.id}/commands", headers=h, json={
        "kind": "export_recording",
        "payload": {"camera_id": cam.id, "start": t.isoformat() + "Z", "end": (t + timedelta(minutes=1)).isoformat() + "Z"}
    }).get_json()
    client.get("/api/edge/commands", headers=key)

    def up(k, **over):
        data = {"command_id": str(cmd["id"]), "camera_id": str(cam.id), "start": t.isoformat() + "Z",
                "end": (t + timedelta(seconds=60)).isoformat() + "Z",
                "segment": (io.BytesIO(b"\x1aE\xdf\xa3data"), "s.webm", "video/webm")}
        data.update(over)
        return client.post("/api/edge/recordings", headers=k, data=data, content_type="multipart/form-data")
    assert up(other_key).status_code == 404                                    # another shop's box
    assert up(key, camera_id=str(other_cam.id)).status_code == 400              # not the asked-for camera
    far = (t + timedelta(hours=3)).isoformat() + "Z"
    assert up(key, start=far, end=far).status_code == 400                       # outside the asked-for time
    assert up(key, segment=(io.BytesIO(b"MZ-not-video"), "s.exe", "x")).status_code == 400
    assert up(key).status_code == 201


def test_footage_requests_are_validated(client, app):
    h, cam, agent, key = _export_setup(client, "export-valid@example.com")
    t = datetime(2026, 12, 24, 6, 0, 0)

    def ask(payload):
        return client.post(f"/api/edge-agents/{agent.id}/commands", headers=h,
                           json={"kind": "export_recording", "payload": payload})
    assert ask({"camera_id": cam.id, "start": t.isoformat() + "Z",
                "end": (t + timedelta(minutes=11)).isoformat() + "Z"}).status_code == 400   # over 10 minutes
    assert ask({"camera_id": cam.id, "start": t.isoformat(), "end": t.isoformat() + "Z"}).status_code == 400  # no zone
    assert ask({"camera_id": 999999, "start": t.isoformat() + "Z",
                "end": (t + timedelta(minutes=1)).isoformat() + "Z"}).status_code == 400
    assert EdgeCommand.query.filter_by(kind="export_recording").count() == 0
