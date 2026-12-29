"""USB cameras and HDMI capture sticks, including a DVR's screen that shows several cameras in a grid.

  usb://0          the whole picture of USB device 0
  usb://0/2x2/3    the third camera (left to right, top to bottom) of a 2x2 grid on USB device 0

A USB device can be opened only once, so every camera cut from it shares one reader.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Optional

# Without this, Windows can take half a minute to open a capture stick.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

GRIDS = (2, 3, 4)  # cameras per side: 4, 9 or 16 on one screen
OPEN_TIMEOUT_S = 20.0
READ_TIMEOUT_S = 8.0
LINGER_S = 10.0  # keep the device open this long after its last user, so checking 16 cameras opens it once
EMPTY_DETAIL = 4.0  # below this spread of brightness a grid cell is a flat colour: no camera there

_URL_RX = re.compile(r"^usb://(\d?)(?:/([2-4])x([2-4])/(\d{1,2}))?/?$", re.IGNORECASE)


def parse_usb_url(url: str) -> Optional[tuple[int, int, int]]:
    """(device, cameras per side, cell counted from 1), or None. A whole picture is a grid of 1."""
    m = _URL_RX.match(url or "")
    if not m:
        return None
    index = int(m[1] or 0)
    if m[2] is None:
        return index, 1, 1
    side, cell = int(m[2]), int(m[4])
    return (index, side, cell) if m[2] == m[3] and 1 <= cell <= side * side else None


def usb_url(index: int, side: int = 1, cell: int = 1) -> str:
    return f"usb://{int(index)}" + (f"/{side}x{side}/{cell}" if side > 1 else "")


def crop_cell(frame: np.ndarray, side: int, cell: int) -> np.ndarray:
    h, w = frame.shape[:2]
    row, col = divmod(cell - 1, side)
    return frame[row * h // side:(row + 1) * h // side, col * w // side:(col + 1) * w // side]


def looks_empty(frame: np.ndarray) -> bool:
    return float(frame.std(axis=(0, 1)).max()) < EMPTY_DETAIL


def _open_device(index: int) -> Any:
    return cv2.VideoCapture(index)


class _Device:
    """One open USB device: a thread reads it and keeps the newest picture for everyone who uses it."""

    def __init__(self, index: int) -> None:
        self.index = index
        self.cond = threading.Condition()
        self.users = 0
        self.idle_since = time.monotonic()
        self.full_hd = False  # a grid needs the full picture; a plain webcam keeps its own default size
        self.opened: Optional[bool] = None
        self.closed = False
        self.frame: Optional[np.ndarray] = None
        self.seq = 0
        self.fps = 0.0
        threading.Thread(target=self._run, daemon=True, name=f"usb-{index}").start()

    def _run(self) -> None:
        cap = None
        try:
            cap = _open_device(self.index)
            ok = bool(cap.isOpened())
            with self.cond:
                self.opened = ok
                self.cond.notify_all()
            sized = False
            while ok:
                with self.cond:
                    if self.users == 0 and time.monotonic() - self.idle_since > LINGER_S:
                        self.closed = True
                        break
                    resize = self.full_hd and not sized
                if resize:
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # USB 2 sticks reach 1080p only as MJPG
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
                    sized = True
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                with self.cond:
                    if self.full_hd and not sized:
                        continue  # asked for while this picture was being read: it is still the small one
                    self.frame, self.seq = frame, self.seq + 1
                    self.fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                    self.cond.notify_all()
        finally:
            with self.cond:
                self.closed = True
                self.opened = bool(self.opened)
                self.frame = None
                self.cond.notify_all()
            if cap is not None:
                cap.release()
            with _lock:
                if _devices.get(self.index) is self:
                    del _devices[self.index]


_devices: dict[int, _Device] = {}
_lock = threading.Lock()


def _acquire(index: int, full_hd: bool) -> Optional[_Device]:
    """The shared reader of a device. A reader that is just closing is waited for: the device is still taken."""
    deadline = time.monotonic() + OPEN_TIMEOUT_S
    while time.monotonic() < deadline:
        with _lock:
            dev = _devices.get(index)
            if dev is None:
                dev = _devices[index] = _Device(index)
            with dev.cond:
                if not dev.closed:
                    dev.users += 1
                    if full_hd and not dev.full_hd:
                        dev.full_hd, dev.frame = True, None  # pictures taken at the old size are not used
                    return dev
        time.sleep(0.05)
    return None


class UsbView:
    """What one camera sees of a USB device. Has the parts of cv2.VideoCapture that CamTrack uses."""

    def __init__(self, url: str) -> None:
        self._dev: Optional[_Device] = None
        self._seen = 0
        parsed = parse_usb_url(url)
        if parsed is None:
            return
        index, self.side, self.cell = parsed
        dev = _acquire(index, full_hd=self.side > 1)
        if dev is None:
            return
        self._dev = dev
        with dev.cond:
            self._seen = dev.seq
            dev.cond.wait_for(lambda: dev.opened is not None, OPEN_TIMEOUT_S)
            opened = bool(dev.opened) and not dev.closed
        if not opened:
            self.release()

    def isOpened(self) -> bool:  # noqa: N802 (same name as OpenCV)
        return self._dev is not None

    def read(self) -> tuple[bool, Optional[np.ndarray]]:
        dev = self._dev
        if dev is None:
            return False, None
        with dev.cond:
            fresh = dev.cond.wait_for(lambda: dev.closed or (dev.frame is not None and dev.seq > self._seen), READ_TIMEOUT_S)
            if not fresh or dev.closed or dev.frame is None:
                return False, None
            self._seen, frame = dev.seq, dev.frame
        # A copy: each camera draws on and blurs its own picture.
        return True, crop_cell(frame, self.side, self.cell).copy()

    def get(self, prop: int) -> float:
        return self._dev.fps if self._dev is not None and prop == cv2.CAP_PROP_FPS else 0.0

    def release(self) -> None:
        dev, self._dev = self._dev, None
        if dev is not None:
            with dev.cond:
                dev.users -= 1
                dev.idle_since = time.monotonic()
