"""Test-only stand-in for an HDMI capture stick showing a DVR's 2x2 screen. Like a real one it can be opened only once
at a time and starts at 640x480. Cells: 1-3 are moving pictures of different colours, 4 is blank."""

from __future__ import annotations

import time
from typing import Any

import cv2
import numpy as np

COLOURS = {1: (200, 40, 40), 2: (40, 200, 40), 3: (40, 40, 200)}  # BGR


class FakeStick:
    in_use = False
    opens = 0
    unplugged = False

    def __init__(self, index: int) -> None:
        self.ok = index == 0 and not FakeStick.in_use and not FakeStick.unplugged
        if self.ok:
            FakeStick.in_use = True
            FakeStick.opens += 1
        self.w, self.h, self.n = 640, 480, 0

    def isOpened(self) -> bool:  # noqa: N802
        return self.ok

    def set(self, prop: int, value: float) -> bool:
        if prop == cv2.CAP_PROP_FRAME_WIDTH:
            self.w = int(value)
        if prop == cv2.CAP_PROP_FRAME_HEIGHT:
            self.h = int(value)
        return True

    def get(self, prop: int) -> float:
        return 25.0 if prop == cv2.CAP_PROP_FPS else 0.0

    def read(self) -> tuple[bool, Any]:
        time.sleep(0.04)
        if not self.ok or FakeStick.unplugged:
            return False, None
        self.n += 1
        frame = np.zeros((self.h, self.w, 3), np.uint8)
        ch, cw = self.h // 2, self.w // 2
        for cell, colour in COLOURS.items():
            y, x = (cell - 1) // 2 * ch, (cell - 1) % 2 * cw
            frame[y:y + ch, x:x + cw] = colour
            for step in range(0, cw, 40):  # stripes, so the picture is sharp and has detail
                cv2.rectangle(frame, (x + step, y + 20), (x + min(step + 18, cw - 1), y + ch - 20), (230, 230, 230), -1)
            at = x + (self.n * 8) % (cw - 60)
            cv2.rectangle(frame, (at, y + ch // 2), (at + 50, y + ch // 2 + 50), (0, 0, 0), -1)
        return True, frame

    def release(self) -> None:
        if self.ok:
            self.ok = FakeStick.in_use = False


def corner_cell(frame: np.ndarray) -> int:
    """Which cell a picture came from, by its corner colour (0 = blank)."""
    b = frame[5, 5].tolist()
    return next((c for c, colour in COLOURS.items() if b == list(colour)), 0)
