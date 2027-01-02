"""Several cameras on one shop PC: one must never stop another, or itself, for good.

Found with four live test cameras: they shared one face detector, which OpenCV does not allow. A camera's thread died on the
error, and the camera stayed off until the shop PC was restarted."""

import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "edge-agent") not in sys.path:
    sys.path.insert(0, str(ROOT / "edge-agent"))

import agent as agent_mod  # noqa: E402
from edge_core import privacy  # noqa: E402


def test_cameras_can_blur_faces_at_the_same_moment():
    rng = np.random.default_rng(1)
    frames = [rng.integers(0, 255, (h, w, 3), np.uint8) for h, w in ((360, 640), (720, 1280), (404, 720), (432, 768), (480, 640), (240, 320))]
    alone = [privacy.blur_faces(f)[1] for f in frames]
    errors, together = [], [set() for _ in frames]

    def camera(i):
        try:
            for _ in range(12):
                together[i].add(privacy.blur_faces(frames[i])[1])
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=camera, args=(i,)) for i in range(len(frames))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert together == [{n} for n in alone]  # and each finds the same as it does alone


def test_a_camera_goes_on_after_an_unexpected_error(monkeypatch):
    class Queue:
        def enqueue(self, *a, **k):
            return 1

        def attach_clip(self, *a, **k):
            pass

    class Detector:
        def detect(self, frame):
            return []

    monkeypatch.setattr(agent_mod, "CRASH_WAIT_SECONDS", 0.05, raising=False)
    worker = agent_mod.CameraWorker({"id": 9, "rtsp_url": str(ROOT / "samples" / "test.mp4"), "zones": []}, Detector(), Queue(), sample_fps=20)
    calls = []

    def tick(frame):
        if frame is not None:
            calls.append(1)
            if len(calls) in (3, 6):
                raise RuntimeError("something nobody thought of")

    monkeypatch.setattr(worker, "_health_tick", tick)
    worker.start()
    try:
        end = time.time() + 20
        while len(calls) < 15 and time.time() < end:
            time.sleep(0.05)
        assert len(calls) >= 15 and worker.is_alive() and worker.status == "online" and worker.error_count == 2
    finally:
        worker.stop()
        worker.join(10)
    assert not worker.is_alive()
