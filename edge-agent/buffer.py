"""Rolling frame buffer and non-blocking post-event clip recorder (5s pre + 10s post).

Clips are VP8 in WebM by default: every current desktop and Android browser plays it, and OpenCV's
bundled FFmpeg can write it. The older MPEG-4 Part 2 ("mp4v") clips do not play in Chrome or Edge.
"""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
import logging
import os
import tempfile
import threading
from typing import Any, Callable
import cv2
import numpy as np

logger = logging.getLogger("edge-agent")

# format name -> (fourcc, file extension, MIME type)
CLIP_FORMATS: dict[str, tuple[str, str, str]] = {
    "webm": ("VP80", ".webm", "video/webm"),
    "mp4v": ("mp4v", ".mp4", "video/mp4"),
}
DEFAULT_CLIP_FORMAT = "webm"
MAX_CLIP_WIDTH = 960  # VP8 at 960x540 took ~31 ms a frame on the Phase 3 test laptop


def fit_width(frame: np.ndarray, max_width: int) -> np.ndarray:
    """Scale a frame down (never up) to max_width, keeping even dimensions for the encoder."""
    h, w = frame.shape[:2]
    if max_width and w > max_width:
        scale = max_width / float(w)
        w, h = max_width, int(round(h * scale))
    w, h = w - (w % 2), h - (h % 2)
    if (h, w) != frame.shape[:2]:
        frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
    return frame


def _encode(frames: list[np.ndarray], fps: float, fourcc: str, suffix: str, max_width: int) -> bytes:
    first = fit_width(frames[0], max_width)
    h, w = first.shape[:2]
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*fourcc), max(1.0, fps), (w, h))
        if not writer.isOpened():
            return b""
        for fr in frames:
            fr = fit_width(fr, max_width)
            if fr.shape[:2] != (h, w):
                fr = cv2.resize(fr, (w, h))
            writer.write(fr)
        writer.release()
        with open(tmp_path, "rb") as fh:
            return fh.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def blur_frame(frame: np.ndarray) -> np.ndarray:
    """Blur faces (OpenCV's frontal-face detector: best effort, it can miss faces turned away or very small).
    If the detector cannot load, blur the whole frame rather than send faces."""
    from edge_core.privacy import _get_face_cascade, blur_faces

    if _get_face_cascade().empty():
        return cv2.GaussianBlur(frame, (0, 0), 25)
    return blur_faces(frame)[0]


def blur_video(data: bytes, suffix: str = ".webm", fmt: str = DEFAULT_CLIP_FORMAT) -> bytes:
    """Decode a recorded segment, blur faces in every frame, and encode it again (Phase 12: exported footage).
    Returns b"" if the segment cannot be decoded or encoded, so the caller never sends it unblurred."""
    fd, src = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        with open(src, "wb") as fh:
            fh.write(data)
        cap = cv2.VideoCapture(src)
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            frames: list[np.ndarray] = []
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                frames.append(blur_frame(frame))
        finally:
            cap.release()
        if not frames:
            return b""
        fps = fps if 0.5 <= fps <= 60 else 5.0
        out, _ = encode_clip(frames, fps=fps, fmt=fmt, max_width=0)
        return out
    finally:
        if os.path.exists(src):
            os.remove(src)


def encode_clip(frames: list[np.ndarray], fps: float = 5.0, fmt: str = DEFAULT_CLIP_FORMAT,
                max_width: int = MAX_CLIP_WIDTH) -> tuple[bytes, str]:
    """Encode BGR frames; returns (bytes, format used). Falls back to mp4v if WebM cannot be written."""
    if not frames:
        return b"", fmt
    fourcc, suffix, _ = CLIP_FORMATS.get(fmt, CLIP_FORMATS[DEFAULT_CLIP_FORMAT])
    data = _encode(frames, fps, fourcc, suffix, max_width)
    if data or fmt == "mp4v":
        return data, fmt
    logger.warning("This OpenCV build cannot write %s clips; using mp4v, which Chrome and Edge cannot play", fmt)
    return _encode(frames, fps, "mp4v", ".mp4", max_width), "mp4v"


def encode_mp4_frames(frames: list[np.ndarray], fps: float = 5.0) -> bytes:
    """Legacy MPEG-4 Part 2 encoder (kept for older callers; not playable in Chrome or Edge)."""
    if not frames:
        return b""
    return _encode(frames, fps, "mp4v", ".mp4", 0)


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

    def encode_clip(self, post_frames: list[np.ndarray], fmt: str = DEFAULT_CLIP_FORMAT) -> tuple[bytes, str]:
        return encode_clip(list(self.frames) + list(post_frames), fps=self.fps, fmt=fmt)


class PostEventClipRecorder:
    """Non-blocking background recorder that collects post-event frames without pausing capture."""

    def __init__(
        self,
        fps: float,
        post_seconds: float,
        on_ready: Callable[[dict[str, Any], bytes, bytes], None],
        clip_format: str = DEFAULT_CLIP_FORMAT,
    ) -> None:
        self.fps = max(1.0, fps)
        self.clip_format = clip_format
        self.post_frame_target = max(1, int(self.fps * post_seconds))
        self.on_ready = on_ready
        self._lock = threading.Lock()
        self._pending: list[dict[str, Any]] = []
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-enc")
        self._futures: list[Future] = []

    def schedule(self, payload: dict[str, Any], snap_bytes: bytes, pre_frames: list[np.ndarray],
                 blur: bool = False) -> None:
        """Register an event to collect `post_frame_target` subsequent frames asynchronously.
        blur: blur faces in every frame of the clip (the shop's face-blur setting)."""
        with self._lock:
            self._pending.append({
                "payload": payload,
                "snap_bytes": snap_bytes,
                "pre_frames": [f.copy() for f in pre_frames],
                "post_frames": [],
                "remaining": self.post_frame_target,
                "blur": blur,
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
            if job.get("blur"):
                all_frames = [blur_frame(fit_width(f, MAX_CLIP_WIDTH)) for f in all_frames]
            clip_bytes, used = encode_clip(all_frames, fps=self.fps, fmt=self.clip_format)
            job["payload"]["clip_format"] = used
            self.on_ready(job["payload"], job["snap_bytes"], clip_bytes)

        self._futures = [f for f in self._futures if not f.done()]
        self._futures.append(self._executor.submit(_task))
