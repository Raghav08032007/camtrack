"""Privacy-by-default face blurring using local OpenCV cascades (no external network calls)."""

from typing import Optional
import cv2
import numpy as np

_CASCADE: Optional[cv2.CascadeClassifier] = None


def _get_face_cascade() -> cv2.CascadeClassifier:
    global _CASCADE
    if _CASCADE is None:
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _CASCADE = cv2.CascadeClassifier(cascade_path)
    return _CASCADE


def blur_faces(frame: np.ndarray, scale_factor: float = 1.15, min_neighbors: int = 4) -> tuple[np.ndarray, int]:
    """Detect faces locally and apply strong Gaussian blur. Returns (annotated_frame, face_count)."""
    output = frame.copy()
    gray = cv2.cvtColor(output, cv2.COLOR_BGR2GRAY)
    cascade = _get_face_cascade()
    if cascade.empty():
        return output, 0

    faces = cascade.detectMultiScale(gray, scaleFactor=scale_factor, minNeighbors=min_neighbors, minSize=(24, 24))
    count = 0
    for (x, y, w, h) in faces:
        roi = output[y : y + h, x : x + w]
        if roi.size == 0:
            continue
        k = max(23, (min(w, h) // 2) | 1)
        output[y : y + h, x : x + w] = cv2.GaussianBlur(roi, (k, k), 30)
        count += 1
    return output, count
