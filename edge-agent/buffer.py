"""Rolling frame buffer for 15-second clips (5s pre + 10s post) and annotated snapshots."""

from collections import deque
import os
import tempfile
import cv2
import numpy as np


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
        all_frames = list(self.frames) + list(post_frames)
        if not all_frames:
            return b""
        h, w = all_frames[0].shape[:2]
        fd, tmp_path = tempfile.mkstemp(suffix=".mp4")
        os.close(fd)
        try:
            writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (w, h))
            for fr in all_frames:
                if fr.shape[:2] != (h, w):
                    fr = cv2.resize(fr, (w, h))
                writer.write(fr)
            writer.release()
            with open(tmp_path, "rb") as fh:
                return fh.read()
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
