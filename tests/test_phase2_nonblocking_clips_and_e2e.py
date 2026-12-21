"""Phase 2/3/4 E2E Tests: Non-Blocking PostEventClipRecorder & Live Edge Replay -> Rules -> Summary."""

import os
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EDGE_DIR = ROOT / "edge-agent"
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))


def test_nonblocking_post_event_clip_recorder_produces_full_mp4():
    from buffer import PostEventClipRecorder, RollingClipBuffer

    recorded: list[tuple[dict, bytes, bytes]] = []
    rec = PostEventClipRecorder(fps=5.0, post_seconds=1.0, on_ready=lambda p, s, c: recorded.append((p, s, c)))
    buf = RollingClipBuffer(fps=5.0, pre_seconds=1.0)  # 5 pre-frames

    # Push 5 pre-event frames
    for i in range(5):
        fr = np.full((120, 160, 3), 40 + i * 10, dtype=np.uint8)
        buf.push(fr)

    snap = buf.snapshot_with_bboxes(buf.frames[-1], [{"label": "person", "confidence": 0.9, "bbox": [0.2, 0.2, 0.5, 0.8]}])
    t0 = time.perf_counter()
    rec.schedule({"type": "intrusion", "camera_id": 1}, snap, list(buf.frames))
    schedule_ms = (time.perf_counter() - t0) * 1000.0
    assert schedule_ms < 50.0  # scheduling must be immediate / non-blocking

    # Feed 5 post-event frames (1.0s @ 5 FPS)
    for i in range(5):
        rec.feed(np.full((120, 160, 3), 120 + i * 10, dtype=np.uint8))

    rec.flush(wait=True)
    assert len(recorded) == 1
    payload, out_snap, clip_bytes = recorded[0]
    assert payload["type"] == "intrusion"
    assert len(out_snap) > 100
    assert len(clip_bytes) > 500

    # Verify the MP4 has 10 readable frames (5 pre + 5 post)
    fd, tmp_mp4 = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        Path(tmp_mp4).write_bytes(clip_bytes)
        cap = cv2.VideoCapture(tmp_mp4)
        count = 0
        while cap.isOpened():
            ok, _ = cap.read()
            if not ok:
                break
            count += 1
        cap.release()
        assert count == 10
    finally:
        if os.path.exists(tmp_mp4):
            os.remove(tmp_mp4)


def test_camera_worker_nonblocking_emit_on_real_sample_frames():
    from agent import CameraWorker
    from tests.fixtures.contour_detector import MockDetector
    from queue_db import EventRetryQueue

    with tempfile.TemporaryDirectory(dir=str(ROOT), ignore_cleanup_errors=True) as td:
        qdb = EventRetryQueue(str(Path(td) / "q.db"))
        cw = CameraWorker(
            cam_cfg={
                "id": 7,
                "rtsp_url": str(ROOT / "samples" / "test.mp4"),
                "post_event_seconds": 0.4,  # 2 frames @ 5 FPS
                "zones": [{"id": 1, "name": "Entry", "type": "intrusion", "polygon_json": [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}, {"x": 0, "y": 1}]}],
            },
            detector=MockDetector(),
            queue_db=qdb,
            sample_fps=5.0,
            cooldown_seconds=5.0,
        )
        fr = np.full((120, 160, 3), 80, dtype=np.uint8)
        cw.buffer.push(fr)
        cw.buffer.push(fr)
        cw._emit_analyzer_events(
            cap=None,
            trigger_frame=fr,
            tracked=[{"track_id": 1, "label": "person", "confidence": 0.9, "bbox": [0.1, 0.1, 0.4, 0.8], "centroid": (0.25, 0.45)}],
            events=[{"event_type": "intrusion", "label": "person", "confidence": 0.9, "severity": "high", "zone_id": 1, "meta": {"zone_name": "Entry"}}],
        )
        # Feed 2 post frames
        cw.post_recorder.feed(fr)
        cw.post_recorder.feed(fr)
        cw.post_recorder.flush(wait=True)

        rows = qdb.peek_all()
        assert len(rows) == 1
        _, payload, snap_bytes, clip_bytes = rows[0]
        assert payload["type"] == "intrusion"
        assert len(snap_bytes) > 100
        assert len(clip_bytes) > 500
