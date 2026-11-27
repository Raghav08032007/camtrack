"""Pure frame and stream health evaluation logic (no Flask imports)."""

import base64
from dataclasses import dataclass, field
from typing import Optional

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
