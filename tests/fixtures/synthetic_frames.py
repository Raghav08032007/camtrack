"""Synthetic frames for unit tests ONLY.

These drawings are not detections and are never imported by production code
(tests/test_phase0_truth.py enforces that). They exercise the OpenCV heuristics
so that a broken code path is caught; they say nothing about real-world accuracy.
"""

import base64

import cv2
import numpy as np


def to_b64(frame: np.ndarray) -> str:
    ok, buf = cv2.imencode(".jpg", frame)
    assert ok
    return base64.b64encode(buf.tobytes()).decode()


def generate_simulated_queue_frames(width: int = 320, height: int = 240) -> list[np.ndarray]:
    """Generate 3 synthetic frames simulating 4 people in a queue and 2 walking away."""
    bg = np.full((height, width, 3), 42, dtype=np.uint8)

    # Frame 1: 4 people in queue
    f_peak = bg.copy()
    for idx in range(4):
        x1 = 45 + idx * 55
        cv2.rectangle(f_peak, (x1, 70), (x1 + 32, 175), (30, 200, 140), -1)

    # Frame 2: 2 people left the queue
    f_after = bg.copy()
    for idx in range(2):
        x1 = 45 + idx * 55
        cv2.rectangle(f_after, (x1, 70), (x1 + 32, 175), (30, 200, 140), -1)

    return [bg, f_peak, f_after]


def generate_simulated_safety_frame(missing_ppe: bool = True) -> np.ndarray:
    """Create a synthetic factory/workshop frame with or without a high-vis vest."""
    img = np.full((240, 320, 3), 50, dtype=np.uint8)
    # Worker silhouette
    cv2.circle(img, (160, 65), 18, (200, 180, 160), -1)
    if missing_ppe:
        # Plain dark shirt (no high-vis vest/helmet)
        cv2.rectangle(img, (135, 85), (185, 175), (70, 70, 85), -1)
    else:
        # Yellow safety helmet + bright orange high-vis vest
        cv2.ellipse(img, (160, 52), (20, 12), 0, 180, 360, (0, 230, 255), -1)
        cv2.rectangle(img, (135, 85), (185, 175), (0, 140, 255), -1)
    return img



def generate_sample_plate_image(plate_text: str = "KA 01 AB 1234") -> np.ndarray:
    """Create a synthetic vehicle rear-view image with a crisp high-contrast license plate."""
    img = np.full((300, 480, 3), 75, dtype=np.uint8)
    # Vehicle bumper
    cv2.rectangle(img, (60, 70), (420, 240), (50, 58, 72), -1)
    # White license plate
    cv2.rectangle(img, (140, 130), (340, 185), (245, 245, 245), -1)
    cv2.rectangle(img, (140, 130), (340, 185), (25, 25, 25), 2)
    cv2.putText(img, plate_text, (152, 168), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    return img



def fallen_person_frame() -> np.ndarray:
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.rectangle(frame, (120, 220), (420, 300), (220, 220, 220), -1)  # wide horizontal blob
    return frame


def kitchen_hygiene_frame() -> np.ndarray:
    frame = np.full((360, 640, 3), 140, dtype=np.uint8)
    cv2.rectangle(frame, (200, 100), (320, 180), (220, 140, 20), -1)  # blue cap/gloves
    return frame


def half_empty_shelf_frame() -> np.ndarray:
    frame = np.full((240, 400, 3), 210, dtype=np.uint8)
    for y in range(20, 220, 25):
        for x in range(10, 180, 25):
            cv2.rectangle(frame, (x, y), (x + 18, y + 18), (40, 80, 160), 2)
    return frame


def cluttered_bin_frame() -> np.ndarray:
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    for y in range(10, 230, 8):
        cv2.line(frame, (10, y), (310, y + 4), (240, 240, 240), 2)
    return frame


def flat_frame(value: int, h: int = 240, w: int = 320) -> np.ndarray:
    return np.full((h, w, 3), value, dtype=np.uint8)


def checkerboard_frame() -> np.ndarray:
    frame = np.full((720, 1280, 3), 120, dtype=np.uint8)
    for y in range(0, 720, 40):
        for x in range(0, 1280, 40):
            if ((x + y) // 40) % 2 == 0:
                cv2.rectangle(frame, (x, y), (x + 40, y + 40), (200, 210, 220), -1)
    return frame
