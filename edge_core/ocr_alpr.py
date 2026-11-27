"""Local license plate & signage region locator (OpenCV + optional OCR hook, no Flask imports)."""

import base64
from typing import Any, Optional
import cv2
import numpy as np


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


def detect_plate_regions(frame: np.ndarray) -> dict[str, Any]:
    """Locate rectangular license plate / signage candidate regions using morphological gradients."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 9, 75, 75)
    edged = cv2.Canny(blur, 40, 160)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    closed = cv2.morphologyEx(edged, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_img, w_img = frame.shape[:2]
    candidates: list[dict[str, Any]] = []
    annotated = frame.copy()

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:20]:
        x, y, w, h = cv2.boundingRect(cnt)
        if h == 0:
            continue
        aspect = w / float(h)
        area_ratio = (w * h) / float(w_img * h_img)
        if 2.0 <= aspect <= 5.5 and 0.01 <= area_ratio <= 0.25 and w >= 60 and h >= 18:
            candidates.append(
                {
                    "x": round(x / w_img, 4),
                    "y": round(y / h_img, 4),
                    "w": round(w / w_img, 4),
                    "h": round(h / h_img, 4),
                    "aspect_ratio": round(aspect, 2),
                }
            )
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (16, 185, 129), 2)
            cv2.putText(annotated, "PLATE/SIGN", (x, max(16, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (16, 185, 129), 2)

    crop_b64: Optional[str] = None
    if candidates:
        c0 = candidates[0]
        x1 = int(c0["x"] * w_img)
        y1 = int(c0["y"] * h_img)
        x2 = int((c0["x"] + c0["w"]) * w_img)
        y2 = int((c0["y"] + c0["h"]) * h_img)
        crop = frame[y1:y2, x1:x2]
        if crop.size > 0:
            _, cbuf = cv2.imencode(".jpg", crop)
            crop_b64 = base64.b64encode(cbuf.tobytes()).decode("ascii")

    _, abuf = cv2.imencode(".jpg", annotated)
    return {
        "engine": "opencv-contour-alpr",
        "candidates_found": len(candidates),
        "candidates": candidates,
        "plate_crop_b64": crop_b64,
        "annotated_b64": base64.b64encode(abuf.tobytes()).decode("ascii"),
    }
