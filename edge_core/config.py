"""Configuration dataclasses for edge_core stream and health checks."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HealthThresholds:
    """Configurable thresholds for camera health evaluation."""

    dark_mean_threshold: float = 35.0
    blur_laplacian_threshold: float = 50.0
    frozen_consecutive_checks: int = 3
    frozen_diff_threshold: float = 1.5
    connect_timeout_seconds: float = 8.0
    degraded_score_threshold: int = 75
