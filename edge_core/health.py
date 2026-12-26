"""Pure frame and stream health evaluation logic (no Flask imports)."""

import base64
from dataclasses import dataclass, field
from typing import Any, Optional

import cv2
import numpy as np

from edge_core.config import HealthThresholds


@dataclass
class HealthResult:
    """Computed health status, score, and diagnostic reasons for a camera check."""

    health_status: str  # OK | DEGRADED | OFFLINE
    health_score: int  # 0..100
    health_reasons: list[str] = field(default_factory=list)
    brightness: Optional[float] = None
    blur_variance: Optional[float] = None
    is_frozen: bool = False
    consecutive_frozen: int = 0
    frame_signature: Optional[str] = None


def compute_brightness(frame: np.ndarray) -> float:
    """Return mean grayscale brightness (0.0 to 255.0)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return float(np.mean(gray))


def compute_blur_variance(frame: np.ndarray) -> float:
    """Return variance of the Laplacian (lower means blurrier)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    return float(lap.var())


def compute_frame_signature(frame: np.ndarray) -> str:
    """Create a compact 32x18 grayscale signature encoded as base64 for frozen-frame detection."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    small = cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA)
    return base64.b64encode(small.tobytes()).decode("ascii")


def frames_are_frozen(sig_a: Optional[str], sig_b: Optional[str], diff_threshold: float = 1.5) -> bool:
    """Return True if two frame signatures differ by less than diff_threshold mean pixel intensity."""
    if not sig_a or not sig_b:
        return False
    arr_a = np.frombuffer(base64.b64decode(sig_a), dtype=np.uint8).astype(np.float32)
    arr_b = np.frombuffer(base64.b64decode(sig_b), dtype=np.uint8).astype(np.float32)
    if arr_a.shape != arr_b.shape:
        return False
    mean_diff = float(np.mean(np.abs(arr_a - arr_b)))
    return mean_diff <= diff_threshold


def evaluate_frame_health(
    frame: Optional[np.ndarray],
    reachable: bool,
    previous_signature: Optional[str] = None,
    previous_frozen_count: int = 0,
    thresholds: Optional[HealthThresholds] = None,
) -> HealthResult:
    """Evaluate camera health from reachability and frame quality metrics."""
    cfg = thresholds or HealthThresholds()

    if not reachable or frame is None:
        return HealthResult(
            health_status="OFFLINE",
            health_score=0,
            health_reasons=["Stream unreachable or no frames received"],
            consecutive_frozen=0,
            frame_signature=None,
        )

    brightness = round(compute_brightness(frame), 2)
    blur_var = round(compute_blur_variance(frame), 2)
    sig = compute_frame_signature(frame)

    if previous_signature and frames_are_frozen(previous_signature, sig, cfg.frozen_diff_threshold):
        frozen_count = previous_frozen_count + 1
    else:
        frozen_count = 1

    is_frozen = frozen_count >= cfg.frozen_consecutive_checks

    score = 100
    reasons: list[str] = []

    if brightness < cfg.dark_mean_threshold:
        score -= 40
        reasons.append(
            f"Image too dark (mean brightness {brightness:.1f} < {cfg.dark_mean_threshold:.1f}); "
            "check lighting, IR LEDs, or lens cover"
        )

    if blur_var < cfg.blur_laplacian_threshold:
        score -= 35
        reasons.append(
            f"Image blurred (Laplacian variance {blur_var:.1f} < {cfg.blur_laplacian_threshold:.1f}); "
            "clean or refocus lens"
        )

    if is_frozen:
        score -= 45
        reasons.append(
            f"Stream frozen (identical frame across {frozen_count} consecutive checks); "
            "restart camera or NVR channel"
        )

    score = max(0, min(100, score))
    if not reasons:
        reasons.append("Stream healthy")
        status = "OK"
    elif score < cfg.degraded_score_threshold or is_frozen or brightness < cfg.dark_mean_threshold or blur_var < cfg.blur_laplacian_threshold:
        status = "DEGRADED"
    else:
        status = "OK"

    return HealthResult(
        health_status=status,
        health_score=score,
        health_reasons=reasons,
        brightness=brightness,
        blur_variance=blur_var,
        is_frozen=is_frozen,
        consecutive_frozen=frozen_count,
        frame_signature=sig,
    )


HEALTH_FIXES: dict[str, str] = {
    "ok": "Camera picture looks normal.",
    "offline": "No video from this camera. Check its power and network cable, then the CamTrack box.",
    "blocked": "The view looks covered or blocked (almost no detail). Remove whatever is in front of the lens.",
    "dark": "The picture is too dark. Add light near the camera, turn on its night (IR) mode, or check nothing is covering the lens.",
    "blurred": "The picture is blurred. Wipe the lens, remove film or spider webs, or refocus.",
    "moved": "The camera view changed compared with setup. Someone may have moved it; point it back and re-check zones.",
    "frozen": "The picture is frozen (same frame for a while). Restart the camera or the NVR channel.",
}


class CameraHealthMonitor:
    """Per-camera state machine for offline/blocked/dark/blurred/moved/frozen.

    A state is reported only after it holds for `confirm_checks` consecutive checks,
    so a person walking past the lens does not raise "blocked".

    "moved" compares the per-pixel median of the last `history` checks (moving people and
    vehicles drop out) with a median reference taken at setup, two ways:
      * shifted: phase correlation finds one confident whole-image shift >= `moved_shift_pct`
        of the frame (camera panned/tilted). A moved object leaves the background at ~0 shift.
      * view_changed: no confident shift, low whole-image similarity and most detailed tiles
        disagree (camera turned to a different view). Needs `view_change_detail_tiles` detailed
        tiles in the reference, because a near-featureless view cannot show it changed.
    With fewer than `min_detail_tiles` detailed tiles the check reports "low_detail" and never
    raises "moved". Thresholds were set on 6 rendered scenes and 1 synthetic clip, not on real
    cameras (EXPERIMENTAL).
    """

    SIZE = (160, 90)  # (w, h) used for the moved check
    GRID = (4, 3)

    def __init__(self, thresholds: Optional[HealthThresholds] = None, confirm_checks: int = 3,
                 blocked_std: float = 8.0, moved_ncc: float = 0.3, history: int = 5,
                 moved_shift_pct: float = 2.5, moved_min_response: float = 0.3,
                 view_change_response: float = 0.25, view_change_tile_fraction: float = 0.6,
                 min_detail_tiles: int = 4, view_change_detail_tiles: int = 7, tile_min_std: float = 4.0,
                 shift_tile_agreement: float = 0.6) -> None:
        from collections import deque

        self.cfg = thresholds or HealthThresholds()
        self.confirm_checks = confirm_checks
        self.blocked_std = blocked_std
        self.moved_ncc = moved_ncc
        self.moved_shift_pct = moved_shift_pct
        self.moved_min_response = moved_min_response
        self.view_change_response = view_change_response
        self.view_change_tile_fraction = view_change_tile_fraction
        self.min_detail_tiles = min_detail_tiles
        self.view_change_detail_tiles = view_change_detail_tiles
        self.tile_min_std = tile_min_std
        self.shift_tile_agreement = shift_tile_agreement
        self._window = cv2.createHanningWindow(self.SIZE, cv2.CV_32F)
        self.history = history
        self._recent: Any = deque(maxlen=history)
        self._ref_frames: list[np.ndarray] = []
        self.reference: Optional[np.ndarray] = None
        self.state = "ok"
        self._candidate = "ok"
        self._count = 0
        self._last_sig: Optional[str] = None
        self._frozen = 0

    @classmethod
    def _small(cls, frame: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        small = cv2.resize(gray, cls.SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
        return cv2.GaussianBlur(small, (3, 3), 0)

    def _tiles(self, a: np.ndarray):
        gx, gy = self.GRID
        th, tw = a.shape[0] // gy, a.shape[1] // gx
        for j in range(gy):
            for i in range(gx):
                yield a[j * th:(j + 1) * th, i * tw:(i + 1) * tw]

    def _detail_tiles(self, a: np.ndarray) -> int:
        return sum(1 for t in self._tiles(a) if float(t.std()) >= self.tile_min_std)

    def _tile_disagreement(self, a: np.ndarray, b: np.ndarray) -> float:
        detailed = disagree = 0
        for ta, tb in zip(self._tiles(a), self._tiles(b)):
            if max(float(ta.std()), float(tb.std())) < self.tile_min_std:
                continue
            detailed += 1
            disagree += self._ncc(ta, tb) < self.moved_ncc
        return disagree / detailed if detailed else 0.0

    def _view_shift(self, ref: np.ndarray, cur: np.ndarray) -> tuple[float, float, float, float]:
        # cv2.phaseCorrelate multiplies its inputs by the window IN PLACE: always pass fresh arrays.
        a = np.ascontiguousarray(ref - ref.mean(), dtype=np.float32)
        b = np.ascontiguousarray(cur - cur.mean(), dtype=np.float32)
        (dx, dy), response = cv2.phaseCorrelate(a, b, self._window)
        return float(dx), float(dy), float(np.hypot(dx / self.SIZE[0], dy / self.SIZE[1]) * 100.0), float(response)

    def _shift_agreement(self, ref: np.ndarray, cur: np.ndarray, dx: float, dy: float) -> float:
        """Share of detailed tiles that line up better once the shift is undone. A panned camera
        moves everything (~1.0); one large object moving over a plain background does not."""
        h, w = ref.shape
        undo = np.float32([[1, 0, -dx], [0, 1, -dy]])
        aligned = cv2.warpAffine(cur, undo, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        better = detailed = 0
        for t_ref, t_cur, t_al in zip(self._tiles(ref), self._tiles(cur), self._tiles(aligned)):
            if float(t_ref.std()) < self.tile_min_std:
                continue
            detailed += 1
            better += self._ncc(t_ref, t_al) > self._ncc(t_ref, t_cur)
        return better / detailed if detailed else 0.0

    def _moved_check(self, median: Optional[np.ndarray]) -> tuple[bool, dict[str, Any]]:
        if self.reference is None or median is None:
            return False, {"view_check": "not_ready"}
        detail = self._detail_tiles(self.reference)
        if detail < self.min_detail_tiles:
            return False, {"view_check": "low_detail", "detail_tiles": detail}
        dx, dy, shift_pct, response = self._view_shift(self.reference, median)
        ncc = self._ncc(median, self.reference)
        info: dict[str, Any] = {"detail_tiles": detail, "shift_pct": round(shift_pct, 1),
                                "shift_conf": round(response, 2), "ncc": round(ncc, 3)}
        if shift_pct >= self.moved_shift_pct and response >= self.moved_min_response:
            agreement = self._shift_agreement(self.reference, median, dx, dy)
            info["shift_agreement"] = round(agreement, 2)
            if agreement >= self.shift_tile_agreement:
                return True, {**info, "view_check": "shifted"}
        if (detail >= self.view_change_detail_tiles and response < self.view_change_response
                and ncc < self.moved_ncc
                and self._tile_disagreement(self.reference, median) >= self.view_change_tile_fraction):
            return True, {**info, "view_check": "view_changed"}
        return False, {**info, "view_check": "same"}

    @staticmethod
    def _ncc(a: np.ndarray, b: np.ndarray) -> float:
        a = a - a.mean()
        b = b - b.mean()
        denom = float(np.sqrt((a * a).sum() * (b * b).sum()))
        return float((a * b).sum() / denom) if denom > 1e-6 else 0.0

    def set_reference(self, frame: np.ndarray) -> None:
        self.reference = self._small(frame)

    def _median_recent(self) -> Optional[np.ndarray]:
        if len(self._recent) < self.history:
            return None
        return np.median(np.stack(list(self._recent)), axis=0).astype(np.float32)

    def raw_state(self, frame: Optional[np.ndarray]) -> tuple[str, dict[str, float]]:
        if frame is None:
            return "offline", {}
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        std = float(gray.std())
        brightness = float(gray.mean())
        blur = compute_blur_variance(frame)
        small = self._small(frame)
        self._recent.append(small)
        moved, view = self._moved_check(self._median_recent())
        # Frozen = byte-identical decoded frames. Live sensors always add noise, so a quiet
        # empty scene is not "frozen"; a stalled encoder/NVR repeats the exact same frame.
        import hashlib

        sig = hashlib.blake2b(np.ascontiguousarray(frame).tobytes(), digest_size=16).hexdigest()
        self._frozen = self._frozen + 1 if sig == self._last_sig else 0
        self._last_sig = sig
        metrics = {"std": round(std, 1), "brightness": round(brightness, 1), "blur": round(blur, 1), **view}
        if brightness < self.cfg.dark_mean_threshold:
            return "dark", metrics
        if std < self.blocked_std:
            return "blocked", metrics
        if blur < self.cfg.blur_laplacian_threshold:
            return "blurred", metrics
        if moved:
            return "moved", metrics
        if self._frozen >= self.cfg.frozen_consecutive_checks:
            return "frozen", metrics
        return "ok", metrics

    def check(self, frame: Optional[np.ndarray]) -> dict[str, Any]:
        raw, metrics = self.raw_state(frame)
        if raw == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = raw, 1
        needed = 1 if raw in ("offline", "ok") else self.confirm_checks
        changed = False
        if self._count >= needed and raw != self.state:
            self.state, changed = raw, True
        elif self.state == "offline" and frame is not None:
            self.state, changed = "ok", True  # video is back; other problems still need confirming
        if raw == "ok" and frame is not None and self.reference is None:
            self._ref_frames.append(self._small(frame))
            if len(self._ref_frames) >= self.history:
                self.reference = np.median(np.stack(self._ref_frames), axis=0).astype(np.float32)
                self._ref_frames = []
        return {"state": self.state, "raw_state": raw, "changed": changed, "fix": HEALTH_FIXES[self.state], "metrics": metrics}


class StreamRateWatchdog:
    """Detects a live stream that is still "connected" but delivering far fewer frames than normal
    (seen in the 2-hour soak: after the PC woke from standby the stream trickled at ~0.2 FPS for
    10 minutes while the agent reported "online"). Feed it the frame rate of each 5-second window.

    The normal rate is the median of windows 2-7 after connecting (window 1 holds the server's
    buffered burst). It reports a stall when `slow_windows` consecutive windows run below
    `fraction` of normal. Streams that normally run under `min_baseline_fps` are not judged.
    """

    def __init__(self, fraction: float = 0.25, slow_windows: int = 3, min_baseline_fps: float = 2.0,
                 baseline_windows: int = 6) -> None:
        self.fraction = fraction
        self.slow_windows = slow_windows
        self.min_baseline_fps = min_baseline_fps
        self.baseline_windows = baseline_windows
        self.reset()

    def reset(self) -> None:
        self._windows = 0
        self._samples: list[float] = []
        self._slow = 0
        self.baseline: Optional[float] = None

    def update(self, window_fps: float) -> bool:
        self._windows += 1
        if self._windows >= 2 and len(self._samples) < self.baseline_windows:
            self._samples.append(float(window_fps))
            if len(self._samples) >= 3:
                self.baseline = float(np.median(self._samples))
        if self.baseline is None or self.baseline < self.min_baseline_fps or len(self._samples) < self.baseline_windows:
            return False
        if window_fps < max(1.0, self.fraction * self.baseline):
            self._slow += 1
        else:
            self._slow = 0
        return self._slow >= self.slow_windows
