"""Phase 3: no event is lost between the edge agent and the server, and the server can prove it.

The agent saves each alert the moment it is detected (with a ledger number), keeps refused uploads in a
rejected list instead of blocking its queue, backs off while the server is unreachable, and reports its
ledger in every heartbeat. The server corrects event times from a wrong edge clock and lists any lost
event numbers.
"""

import io
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from backend.app.edge_routes import clip_extension
from backend.app.extensions import db
from backend.app.models import EdgeAgent, Event
from edge_core.ledger import compress_ranges, expand_ranges
from tests.test_phase2_live_run import _paired_camera

EDGE_DIR = Path(__file__).resolve().parents[1] / "edge-agent"
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))

from agent import UploadBackoff, upload_pending  # noqa: E402
from buffer import PostEventClipRecorder  # noqa: E402
from queue_db import EventRetryQueue  # noqa: E402

WEBM_MAGIC = b"\x1aE\xdf\xa3"


def _payload(cam_id=1, kind="intrusion", **extra):
    return {"camera_id": cam_id, "type": kind, "severity": "high", "meta_json": {"zone_id": None}, **extra}


# ---------- agent ledger and queue ----------

def test_ledger_numbers_every_event_and_survives_a_restart(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    ids = [q.add(_payload()) for _ in range(3)]
    rows = q.peek_all()
    assert [r[1]["delivery"]["seq"] for r in rows] == [1, 2, 3]
    ledger = rows[0][1]["delivery"]["ledger"]
    assert len(ledger) == 32 and all(r[1]["delivery"]["ledger"] == ledger for r in rows)
    q.delete(ids[0])
    q2 = EventRetryQueue(str(tmp_path / "q.db"))  # agent restarted
    q2.add(_payload())
    st = q2.stats()
    assert st["ledger"] == ledger and st["last_seq"] == 4
    assert st["pending"] == 3 and st["pending_ranges"] == [[2, 4]]


def test_an_alert_cut_off_by_a_power_cut_is_sent_without_its_clip(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    row = q.add(_payload(), b"jpeg-bytes", clip_pending=True)
    assert q.peek_all() == []  # waiting for its clip
    assert q.attach_clip(row, b"clip") is True
    assert q.peek_all()[0][3] == b"clip"
    q.add(_payload(), b"jpeg-bytes", clip_pending=True)  # power is cut before this clip is finished
    q2 = EventRetryQueue(str(tmp_path / "q.db"))
    assert q2.recovered_unfinished == 1
    rows = q2.peek_all()
    assert len(rows) == 2
    assert rows[1][1]["meta_json"]["clip_missing"] == "agent stopped before the clip was finished"
    assert rows[1][2] == b"jpeg-bytes" and rows[1][3] == b""


def test_full_queue_drops_oldest_clips_but_never_the_alert(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"), max_queue_mb=0.01)  # 10,485 bytes
    for _ in range(4):
        q.add(_payload(), b"s" * 500, b"c" * 4000)
    rows = q.peek_all()
    assert len(rows) == 4  # every alert is still queued
    assert [len(r[3]) for r in rows] == [0, 0, 4000, 4000]  # oldest clips went first
    assert rows[0][1]["meta_json"]["clip_dropped"].startswith("agent queue was full")
    assert q.stats()["clips_dropped"] == 2


class _Resp:
    def __init__(self, code, body=None):
        self.status_code, self._body = code, body

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


def _poster(responses):
    sent = []

    def post(url, headers, data, files, timeout):
        sent.append({"payload": json.loads(data["payload"]), "files": dict(files)})
        nxt = responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
    return post, sent


def test_upload_results_are_classified_and_a_refusal_never_blocks_the_queue(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    for _ in range(5):
        q.add(_payload(), b"snap", b"\x1aE\xdf\xa3webm", clip_pending=False)
    post, sent = _poster([
        _Resp(201, {"event": {}}),
        _Resp(404, {"error": "Camera not found in organization or assigned site"}),  # camera deleted: refused
        _Resp(404),            # an HTML 404 from a proxy is not our API: retried, never dropped
    ])
    res = upload_pending(q, "http://srv", {"X-API-Key": "k"}, post=post, backoff=UploadBackoff())
    assert res == {"sent": 1, "retry": 1, "rejected": 1, "clip_dropped": 0, "auth_error": 0, "waiting": 0}
    st = q.stats()
    assert st["rejected_ranges"] == [[2, 2]] and st["pending_ranges"] == [[3, 5]]
    assert "sent_at" in sent[0]["payload"]
    assert sent[0]["files"]["clip"][0] == "clip.mp4"  # no clip_format: treated as the legacy MP4


def test_server_unreachable_backs_off_and_keeps_everything(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    q.add(_payload())
    backoff = UploadBackoff()
    post, _ = _poster([ConnectionError("refused")])
    assert upload_pending(q, "http://srv", {}, post=post, backoff=backoff)["retry"] == 1
    assert backoff.next_attempt > 0
    post2, sent2 = _poster([])
    assert upload_pending(q, "http://srv", {}, post=post2, backoff=backoff)["waiting"] == 1
    assert sent2 == [] and q.stats()["pending"] == 1


def test_too_large_clip_is_dropped_and_the_alert_resent(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    q.add(_payload(clip_format="webm"), b"snap", b"\x1aE\xdf\xa3" + b"x" * 100)
    post, sent = _poster([_Resp(413), _Resp(201, {})])
    upload_pending(q, "http://srv", {}, post=post)
    upload_pending(q, "http://srv", {}, post=post)
    assert sent[0]["files"]["clip"][0] == "clip.webm" and sent[0]["files"]["clip"][2] == "video/webm"
    assert "clip" not in sent[1]["files"] and sent[1]["payload"]["meta_json"]["clip_dropped"]
    assert q.stats()["pending"] == 0 and q.stats()["clips_dropped"] == 1


def test_auth_refusal_and_server_errors_keep_the_event(tmp_path):
    q = EventRetryQueue(str(tmp_path / "q.db"))
    q.add(_payload())
    backoff = UploadBackoff()
    post, _ = _poster([_Resp(401, {"error": "Invalid or missing edge API key"})])
    assert upload_pending(q, "http://srv", {}, post=post, backoff=backoff)["auth_error"] == 1
    assert backoff.next_attempt - datetime.now().timestamp() > 10  # waits at least 15 s
    backoff.reset()
    post, _ = _poster([_Resp(503)])
    upload_pending(q, "http://srv", {}, post=post, backoff=backoff)
    with sqlite3.connect(tmp_path / "q.db") as conn:
        attempts, next_try = conn.execute("SELECT attempts, next_try_at FROM pending_events").fetchone()
    assert attempts == 1 and next_try > datetime.now().timestamp()
    assert q.stats()["pending"] == 1


def test_ranges_round_trip_and_reject_nonsense():
    assert compress_ranges([5, 1, 2, 3, 9, 10]) == [[1, 3], [5, 5], [9, 10]]
    assert expand_ranges([[1, 3], [9, 10]]) == {1, 2, 3, 9, 10}
    with pytest.raises(ValueError):
        expand_ranges([[5, 1]])
    with pytest.raises(ValueError):
        expand_ranges([[1, 10_000_000]])


# ---------- clips ----------

def test_alert_clips_are_webm_that_browsers_can_play():
    got = []
    rec = PostEventClipRecorder(fps=5.0, post_seconds=1.0, on_ready=lambda p, s, c: got.append((p, c)))
    frames = [np.full((720, 1280, 3), 60 + i * 10, dtype=np.uint8) for i in range(5)]
    rec.schedule({"row_ids": [1]}, b"snap", frames)
    for f in frames:
        rec.feed(f)
    rec.flush(wait=True)
    payload, clip = got[0]
    assert payload["clip_format"] == "webm" and clip[:4] == WEBM_MAGIC
    assert clip_extension(clip) == ".webm"
    assert clip_extension(b"\x00\x00\x00\x18ftypmp42") == ".mp4" and clip_extension(b"garbage!") is None


# ---------- server side ----------

def _now_iso(delta_s=0.0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_s)).isoformat()


def _send(client, key, payload, clip=None):
    data = {"payload": json.dumps(payload)}
    if clip is not None:
        data["clip"] = (io.BytesIO(clip), "clip.webm", "video/webm")
    return client.post("/api/edge/events", headers=key, data=data, content_type="multipart/form-data")


def test_heartbeat_records_delivery_report_and_clock_offset(client, app):
    h, cam, agent, key = _paired_camera(client, "hb3@example.com")
    report = {"ledger": "a" * 32, "last_seq": 7, "pending": 1, "pending_ranges": [[7, 7]],
              "rejected_ranges": [[3, 3]], "rejected_total": 1, "clips_dropped": 0, "snapshots_dropped": 0,
              "queue_bytes": 1200, "oldest_pending_s": 4.0}
    res = client.post("/api/edge/heartbeat", headers=key,
                      json={"agent_time": _now_iso(-120), "delivery": report, "cameras": []})
    assert res.status_code == 200
    db.session.expire_all()
    a = db.session.get(EdgeAgent, agent.id)
    assert 119 <= a.clock_skew_s <= 125  # the agent's clock is two minutes slow
    assert a.delivery_json["last_seq"] == 7 and a.delivery_json["rejected_ranges"] == [[3, 3]]
    bad = {**report, "pending_ranges": [[9, 2]]}
    client.post("/api/edge/heartbeat", headers=key, json={"delivery": bad, "cameras": []})
    db.session.expire_all()
    assert db.session.get(EdgeAgent, agent.id).delivery_json["pending_ranges"] == [[7, 7]]  # malformed ignored


def test_event_times_are_corrected_for_a_fast_edge_clock(client, app):
    h, cam, agent, key = _paired_camera(client, "clock@example.com")
    # No heartbeat yet: the event claims to be 10 minutes in the future, but it was sent "now" by that clock.
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "severity": "high",
                              "occurred_at": _now_iso(600), "sent_at": _now_iso(601), "meta_json": {}})
    assert res.status_code == 201
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    assert abs((evt.occurred_at - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds()) < 10
    assert evt.meta_json["latency"]["clock_corrected_s"] < -590
    # With a heartbeat, the measured offset is used for every event.
    client.post("/api/edge/heartbeat", headers=key, json={"agent_time": _now_iso(600), "cameras": []})
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "severity": "high",
                              "occurred_at": _now_iso(600 - 30), "meta_json": {}})
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    age = (datetime.now(timezone.utc).replace(tzinfo=None) - evt.occurred_at).total_seconds()
    assert 25 <= age <= 40  # it happened 30 s ago


def test_a_late_heartbeat_does_not_shift_event_times(client, app):
    # Found in the Phase 3 soak: after a 2-minute network outage a heartbeat built during the outage arrived about
    # a minute late, looked like a slow clock, and the next real event was "corrected" into the future and refused.
    h, cam, agent, key = _paired_camera(client, "lateclock@example.com")
    late = {"agent_time": _now_iso(-60), "clock_offset_s": 0.05, "clock_rtt_s": 0.02, "cameras": []}
    assert client.post("/api/edge/heartbeat", headers=key, json=late).status_code == 200
    db.session.expire_all()
    assert db.session.get(EdgeAgent, agent.id).clock_skew_s == 0.05  # the measured round-trip offset wins
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "severity": "high",
                              "occurred_at": _now_iso(-5), "meta_json": {}})
    assert res.status_code == 201
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    assert "clock_corrected_s" not in evt.meta_json["latency"]
    # A slow round trip cannot bound the error, so it changes nothing (and the bare clock reading is not used).
    client.post("/api/edge/heartbeat", headers=key,
                json={"agent_time": _now_iso(-300), "clock_offset_s": 300.0, "clock_rtt_s": 9.0, "cameras": []})
    for bad in ({"clock_offset_s": True, "clock_rtt_s": 0.1}, {"clock_offset_s": "nan", "clock_rtt_s": 0.1},
                {"clock_offset_s": 5.0, "clock_rtt_s": -1}, {"clock_offset_s": 1e12, "clock_rtt_s": 0.1}):
        assert client.post("/api/edge/heartbeat", headers=key, json={**bad, "cameras": []}).status_code == 200
    db.session.expire_all()
    assert db.session.get(EdgeAgent, agent.id).clock_skew_s == 0.05


def test_an_event_still_in_the_future_after_correction_is_kept_at_its_arrival_time(client, app):
    h, cam, agent, key = _paired_camera(client, "futureclock@example.com")
    # An older agent's heartbeat that arrived two minutes late: the server believes the clock is 2 minutes slow.
    client.post("/api/edge/heartbeat", headers=key, json={"agent_time": _now_iso(-120), "cameras": []})
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "severity": "high",
                              "occurred_at": _now_iso(-1), "meta_json": {}})
    assert res.status_code == 201  # never refused: the alert is real even if its time is not
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    assert abs((evt.occurred_at - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds()) < 10
    assert evt.meta_json["latency"]["time_from_arrival"] is True


def test_agent_measures_its_clock_offset_from_the_heartbeat_round_trip():
    from agent import clock_sample
    server = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)
    sent = server.timestamp() - 120.4  # this PC's clock is 2 minutes slow; the round trip took 0.8 s
    sample = clock_sample({"received_at": server.replace(tzinfo=None).isoformat() + "Z"}, sent, sent + 0.8)
    assert sample == {"offset": 120.0, "rtt": 0.8}
    assert clock_sample({}, 1.0, 2.0) is None
    assert clock_sample({"received_at": "yesterday"}, 1.0, 2.0) is None
    assert clock_sample(None, 1.0, 2.0) is None
    assert clock_sample({"received_at": server.isoformat()}, 5.0, 4.0) is None  # clock went backwards mid-call


def test_unreadable_clip_is_left_out_but_the_alert_is_kept(client, app):
    h, cam, agent, key = _paired_camera(client, "clip3@example.com")
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "meta_json": {}}, clip=b"not a video")
    assert res.status_code == 201
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    assert evt.clip_path is None and evt.meta_json["clip_rejected"] == "not a WebM or MP4 file"
    res = _send(client, key, {"camera_id": cam.id, "type": "intrusion", "meta_json": {}}, clip=WEBM_MAGIC + b"x" * 64)
    assert res.get_json()["event"]["clip_url"].endswith(".webm.enc")  # stored encrypted, decrypted when served


def _client_post(client):
    """requests.post-shaped adapter over the Flask test client, so the real agent code talks to the server."""
    def post(url, headers, data, files, timeout):
        body = dict(data)
        for field, (name, raw, mime) in files.items():
            body[field] = (io.BytesIO(raw), name, mime)
        r = client.post(url.replace("http://srv", ""), headers=headers, data=body, content_type="multipart/form-data")
        return _Resp(r.status_code, r.get_json(silent=True))
    return post


def test_delivery_report_proves_no_event_was_lost_and_names_any_that_was(client, app, tmp_path):
    h, cam, agent, key = _paired_camera(client, "ledger@example.com")
    q = EventRetryQueue(str(tmp_path / "q.db"))
    for i in range(6):
        q.add({"camera_id": cam.id if i != 2 else 999_999, "source_uid": None, "type": "intrusion",
               "severity": "high", "occurred_at": _now_iso(-5), "meta_json": {}}, b"jpg")
    q.add({"camera_id": cam.id, "type": "intrusion", "severity": "high", "occurred_at": _now_iso(-1),
           "meta_json": {}}, b"jpg", clip_pending=True)  # still recording its clip
    post = _client_post(client)
    for _ in range(3):
        upload_pending(q, "http://srv", key, post=post)
    hb = client.post("/api/edge/heartbeat", headers=key, json={"delivery": q.stats(), "cameras": []})
    assert hb.status_code == 200
    rep = client.get("/api/accuracy/delivery", headers=h).get_json()["agents"][0]
    assert rep["status"] == "ok", rep
    assert (rep["last_seq"], rep["received"], rep["pending"], rep["rejected"], rep["lost"]) == (7, 5, 1, 1, 0)
    # Now lose one on purpose: delete seq 4 on the server (as if it never arrived).
    db.session.delete(Event.query.filter_by(agent_seq=4).one())
    db.session.commit()
    rep = client.get("/api/accuracy/delivery", headers=h).get_json()["agents"][0]
    assert rep["status"] == "events_lost" and rep["lost"] == 1 and rep["lost_ranges"] == [[4, 4]]
    # Another shop sees nothing of this agent.
    other, *_ = _paired_camera(client, "ledger-other@example.com")
    assert all(a["agent_id"] != agent.id for a in client.get("/api/accuracy/delivery", headers=other).get_json()["agents"])


def test_soak_test_events_go_through_the_real_alert_path_and_are_off_by_default():
    """test_events_every_seconds makes the worker raise a labelled "Test alert" on a timer, with a snapshot and a
    clip, stamped by the ledger like any alert. Without the setting there are none."""
    import tempfile
    import time as _time

    from agent import CameraWorker
    from queue_db import EventRetryQueue

    class _NoPeople:
        def detect(self, frame):
            return []

    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        made = {}
        for name, every in (("off", 0.0), ("on", 0.6)):
            qdb = EventRetryQueue(str(Path(td) / f"{name}.db"))
            w = CameraWorker({"id": 3, "rtsp_url": str(root / "samples" / "test.mp4"), "post_event_seconds": 0.4},
                             _NoPeople(), qdb, sample_fps=5.0, test_event_seconds=every)
            w.start()
            _time.sleep(2.5)
            w.stop()
            w.join(timeout=5)
            w.post_recorder.flush(wait=True)
            made[name] = qdb
        assert made["off"].peek_all() == []
        rows = made["on"].peek_all()
        assert len(rows) >= 2
        _, payload, snap, clip = rows[0]
        assert payload["type"] == "test_alert" and payload["severity"] == "low"
        assert payload["meta_json"]["source"] == "timed_test" and payload["meta_json"]["test"] is True
        assert payload["delivery"]["seq"] == 1 and len(snap) > 100 and clip[:4] == b"\x1a\x45\xdf\xa3"  # WebM


def test_with_face_blur_on_alert_snapshots_and_clips_are_blurred_on_the_agent(monkeypatch):
    import tempfile

    import agent as agent_mod
    import buffer as buffer_mod
    from agent import CameraWorker
    from queue_db import EventRetryQueue

    painted = []

    def fake_blur(frame):
        painted.append(frame.shape)
        return np.zeros_like(frame)

    monkeypatch.setattr(agent_mod, "blur_frame", fake_blur)
    monkeypatch.setattr(buffer_mod, "blur_frame", fake_blur)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        qdb = EventRetryQueue(str(Path(td) / "q.db"))
        w = CameraWorker({"id": 5, "rtsp_url": "rtsp://x", "post_event_seconds": 0.4}, None, qdb, sample_fps=5.0)
        w.privacy_blur = True
        bright = np.full((360, 640, 3), 220, np.uint8)
        w.buffer.push(bright)
        w._emit_analyzer_events(None, bright, [], [{"event_type": "intrusion", "severity": "high", "label": "person",
                                                     "confidence": 0.9}])
        w.post_recorder.feed(bright)
        w.post_recorder.feed(bright)
        w.post_recorder.flush(wait=True)
        _, payload, snap, clip = qdb.peek_all()[0]
        assert payload["meta_json"]["faces_blurred"] is True
        import cv2

        assert cv2.imdecode(np.frombuffer(snap, np.uint8), cv2.IMREAD_COLOR).max() < 10  # snapshot blurred
        assert len(painted) == 1 + 3  # the snapshot, then every clip frame (1 before + 2 after)


def test_a_silent_camera_is_reported_offline_while_its_read_is_still_waiting():
    """A pulled cable gives silence, not an error: the status sent to the server turns offline once fewer than
    STALL_MIN_FRAMES pictures arrived in STALL_OFFLINE_S, even though the worker's read call has not returned.
    One stray picture does not count: FFmpeg hands out a picture it held back each time a read times out."""
    from agent import STALL_MIN_FRAMES, STALL_OFFLINE_S, CameraWorker

    w = CameraWorker({"id": 9, "rtsp_url": "rtsp://x"}, None, None)
    w.status, w.connected_at = "online", 900.0
    for i in range(15):  # a healthy stream, then silence from t = 1000
        w.note_frame(1000.0 - 1 + i / 15)
    assert w.reported_status(now=1000.0 + STALL_OFFLINE_S - 2) == "online"
    w.note_frame(1000.0 + 8.1)  # one held-back picture released by a read timeout
    assert w.reported_status(now=1000.0 + STALL_OFFLINE_S + 0.1) == "offline"
    assert STALL_MIN_FRAMES >= 2
    w.status = "degraded"
    assert w.reported_status(now=1000.0 + STALL_OFFLINE_S + 1) == "degraded"
    # Just connected: not judged until it has had STALL_OFFLINE_S to send pictures.
    w.status, w.connected_at = "online", 2000.0
    w.note_frame(2000.5)
    assert w.reported_status(now=2001.0) == "online"
    # A slow camera (1 picture a second) stays online.
    for t in range(2001, 2030):
        w.note_frame(float(t))
    assert w.reported_status(now=2030.5) == "online"


def test_streams_are_decoded_on_one_thread_so_no_pictures_are_held_back(monkeypatch):
    import agent as agent_mod
    from agent import CameraWorker

    seen = {}

    class FakeCapture:
        def __init__(self, url, backend=None, params=None):
            seen["params"] = list(params or [])

    monkeypatch.setattr(agent_mod.cv2, "VideoCapture", FakeCapture)
    CameraWorker({"id": 9, "rtsp_url": "rtsp://cam/x"}, None, None)._open_capture()
    params = dict(zip(seen["params"][::2], seen["params"][1::2]))
    assert params[agent_mod.cv2.CAP_PROP_N_THREADS] == agent_mod.DECODE_THREADS == 1
    assert params[agent_mod.cv2.CAP_PROP_READ_TIMEOUT_MSEC] == agent_mod.READ_TIMEOUT_MS


def test_an_unreachable_camera_is_retried_at_least_every_8_seconds_and_logged_sparingly():
    from agent import MAX_RETRY_WAIT_S, retry_wait, should_log_retry

    assert [retry_wait(n) for n in range(1, 7)] == [1.0, 2.0, 4.0, 8.0, 8.0, 8.0]
    assert MAX_RETRY_WAIT_S == 8.0
    logged = [n for n in range(1, 1001) if should_log_retry(n)]
    assert logged[:5] == [1, 2, 4, 8, 16] and len(logged) < 30  # a dead camera does not flood the log


def test_agent_evidence_is_encrypted_on_disk_and_served_decrypted_only_to_its_shop(client, app):
    from tests.test_phase2_live_run import _paired_camera

    h, cam, ag, key = _paired_camera(client, "enc-at-rest@test.com")
    other_h, *_ = _paired_camera(client, "enc-other@test.com")
    root = Path(__file__).resolve().parent / "fixtures"
    clip = (Path(__file__).resolve().parents[1] / "frontend" / "e2e" / "fixtures" / "clip.webm").read_bytes()
    snap = (Path(__file__).resolve().parents[1] / "frontend" / "e2e" / "fixtures" / "snapshot.jpg").read_bytes()
    res = client.post("/api/edge/events", headers=key, content_type="multipart/form-data", data={
        "payload": json.dumps({"camera_id": cam.id, "type": "intrusion", "severity": "high"}),
        "snapshot": (io.BytesIO(snap), "s.jpg"), "clip": (io.BytesIO(clip), "c.webm")})
    assert res.status_code == 201, res.get_json()
    evt = res.get_json()["event"]
    storage = app.config["STORAGE"]
    for url, plain in ((evt["snapshot_url"], snap), (evt["clip_url"], clip)):
        stored_key = url.removeprefix("/api/storage/")
        on_disk = storage.get_path(stored_key).read_bytes()
        assert plain not in on_disk and on_disk[:4] != plain[:4]  # not readable on disk
        served = client.get(url, headers=h)
        assert served.status_code == 200 and served.data == plain  # the shop's users get the original
        assert client.get(url, headers=other_h).status_code == 404
        assert client.get(url).status_code == 401
    assert client.get(evt["clip_url"], headers=h).mimetype == "video/webm"
    # the evidence pack hashes and zips the original bytes
    pack = client.get(f"/api/events/{evt['id']}/evidence-pack", headers=h)
    assert pack.status_code == 200
    import zipfile

    with zipfile.ZipFile(io.BytesIO(pack.data)) as z:
        assert z.read("clip.webm") == clip and z.read("snapshot.jpg") == snap  # named by what they are

    # an alert with neither: nothing is made up in its evidence pack
    bare = client.post("/api/edge/events", headers=key, json={"camera_id": cam.id, "type": "intrusion"}).get_json()["event"]
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/events/{bare['id']}/evidence-pack", headers=h).data)) as z:
        assert set(z.namelist()) == {"event.json", "manifest.sha256", "chain_of_custody.txt"}
        assert "Snapshot: none was saved for this event" in z.read("chain_of_custody.txt").decode()
