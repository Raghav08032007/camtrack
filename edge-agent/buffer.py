"""Rolling frame buffer and non-blocking post-event clip recorder (5s pre + 10s post)."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
import os
import tempfile
import threading
from typing import Any, Callable
import cv2
import numpy as np


def encode_mp4_frames(frames: list[np.ndarray], fps: float = 5.0) -> bytes:
    """Encode a list of BGR frames into MP4 bytes without mutating shared buffers."""
    if not frames:
        return b""
    h, w = frames[0].shape[:2]
    fd, tmp_path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*"mp4v"), max(1.0, fps), (w, h))
        for fr in frames:
            if fr.shape[:2] != (h, w):
                fr = cv2.resize(fr, (w, h))
            writer.write(fr)
        writer.release()
        with open(tmp_path, "rb") as fh:
            return fh.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


class RollingClipBuffer:
    """Maintains a rolling buffer of frames at `fps`."""

    def __init__(self, fps: float = 5.0, pre_seconds: float = 5.0) -> None:
        self.fps = max(1.0, fps)
        self.max_frames = int(self.fps * pre_seconds)
        self.frames: deque[np.ndarray] = deque(maxlen=self.max_frames)

    def push(self, frame: np.ndarray) -> None:
        self.frames.append(frame.copy())

    def snapshot_with_bboxes(self, frame: np.ndarray, detections: list[dict]) -> bytes:
        out = frame.copy()
        h, w = out.shape[:2]
        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            p1 = (int(x1 * w), int(y1 * h))
            p2 = (int(x2 * w), int(y2 * h))
            cv2.rectangle(out, p1, p2, (16, 185, 129), 2)
            label = f"{det['label']} {det['confidence']:.2f}"
            cv2.putText(out, label, (p1[0], max(15, p1[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (16, 185, 129), 2)
        ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            raise ValueError("Failed to encode snapshot")
        return buf.tobytes()

    def encode_mp4(self, post_frames: list[np.ndarray]) -> bytes:
        return encode_mp4_frames(list(self.frames) + list(post_frames), fps=self.fps)


class PostEventClipRecorder:
    """Non-blocking background recorder that collects post-event frames without pausing capture."""

    def __init__(
        self,
        fps: float,
        post_seconds: float,
        on_ready: Callable[[dict[str, Any], bytes, bytes], None],
    ) -> None:
        self.fps = max(1.0, fps)
        self.post_frame_target = max(1, int(self.fps * post_seconds))
        self.on_ready = on_ready
        self._lock = threading.Lock()
        self._pending: list[dict[str, Any]] = []
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-enc")
        self._futures: list[Future] = []

    def schedule(self, payload: dict[str, Any], snap_bytes: bytes, pre_frames: list[np.ndarray]) -> None:
        """Register an event to collect `post_frame_target` subsequent frames asynchronously."""
        with self._lock:
            self._pending.append({
                "payload": payload,
                "snap_bytes": snap_bytes,
                "pre_frames": [f.copy() for f in pre_frames],
                "post_frames": [],
                "remaining": self.post_frame_target,
            })

    def feed(self, frame: np.ndarray) -> None:
        """Feed one newly captured frame to all pending clip windows (O(1) per frame, non-blocking)."""
        completed: list[dict[str, Any]] = []
        with self._lock:
            still_waiting: list[dict[str, Any]] = []
            for job in self._pending:
                job["post_frames"].append(frame.copy())
                job["remaining"] -= 1
                if job["remaining"] <= 0:
                    completed.append(job)
                else:
                    still_waiting.append(job)
            self._pending = still_waiting
        for job in completed:
            self._submit_encode(job)

    def flush(self, wait: bool = True) -> None:
        """Encode any partially-collected clips (e.g., on camera disconnect/shutdown)."""
        with self._lock:
            remaining = list(self._pending)
            self._pending.clear()
        for job in remaining:
            self._submit_encode(job)
        if wait:
            for fut in list(self._futures):
                fut.result(timeout=15)
            self._futures.clear()

    def _submit_encode(self, job: dict[str, Any]) -> None:
        def _task() -> None:
            all_frames = job["pre_frames"] + job["post_frames"]
            clip_bytes = encode_mp4_frames(all_frames, fps=self.fps)
            self.on_ready(job["payload"], job["snap_bytes"], clip_bytes)

        self._futures = [f for f in self._futures if not f.done()]
        self._futures.append(self._executor.submit(_task))
