"""Footfall forecasting using lightweight statistical methods.

No heavy ML libs required — uses pure numpy/scipy approximation of ARIMA.
When `prophet` is installed, it is used for better accuracy.

Endpoints consumed by report_routes.py:
  GET /api/reports/forecast?site_id=<id>&days=7
"""

from __future__ import annotations

import math
from typing import List

import numpy as np


# ── Simple Exponential Smoothing (baseline) ───────────────────────────────────

def simple_exponential_smoothing(series: List[float], alpha: float = 0.3) -> List[float]:
    """Holt's simple exponential smoothing — O(n) no dependencies."""
    if not series:
        return []
    result = [series[0]]
    for val in series[1:]:
        result.append(alpha * val + (1 - alpha) * result[-1])
    return result


# ── Holt-Winters (triple exp smoothing) ──────────────────────────────────────

def holt_winters(
    series: List[float],
    alpha: float = 0.3,
    beta: float = 0.1,
    gamma: float = 0.2,
    season_len: int = 7,
    n_pred: int = 7,
) -> List[float]:
    """
    Holt-Winters triple exponential smoothing with additive seasonality.
    Returns `n_pred` future point forecasts.
    """
    n = len(series)
    if n < 2 * season_len:
        # Fall back to simple extrapolation
        last = simple_exponential_smoothing(series, alpha)[-1] if series else 0.0
        return [max(0.0, last)] * n_pred

    # Initialise
    level = np.mean(series[:season_len])
    trend = (np.mean(series[season_len: 2 * season_len]) - level) / season_len
    seasonals: List[float] = []
    for i in range(season_len):
        s_sum = sum(series[i + j * season_len] for j in range(min(2, n // season_len)))
        seasonals.append(s_sum / min(2, n // season_len) - level)

    fitted: List[float] = []
    for i in range(n):
        s_idx = i % season_len
        value = series[i]
        prev_level, prev_trend = level, trend
        level = alpha * (value - seasonals[s_idx]) + (1 - alpha) * (prev_level + prev_trend)
        trend = beta * (level - prev_level) + (1 - beta) * prev_trend
        seasonals[s_idx] = gamma * (value - prev_level - prev_trend) + (1 - gamma) * seasonals[s_idx]
        fitted.append(level + trend + seasonals[s_idx])

    preds: List[float] = []
    for m in range(1, n_pred + 1):
        s_idx = (n + m - 1) % season_len
        preds.append(max(0.0, level + m * trend + seasonals[s_idx]))

    return [round(p, 1) for p in preds]


# ── Prophet wrapper (optional) ────────────────────────────────────────────────

def _try_prophet(dates: List[str], values: List[float], periods: int) -> List[float] | None:
    """Use Facebook Prophet if installed, return None otherwise."""
    try:
        import pandas as pd  # type: ignore
        from prophet import Prophet  # type: ignore

        df = pd.DataFrame({"ds": pd.to_datetime(dates), "y": values})
        m = Prophet(yearly_seasonality=False, weekly_seasonality=True, daily_seasonality=False)
        m.fit(df)
        future = m.make_future_dataframe(periods=periods)
        forecast = m.predict(future)
        preds = forecast["yhat"].tail(periods).tolist()
        return [max(0.0, round(p, 1)) for p in preds]
    except Exception:
        return None


# ── Public API ─────────────────────────────────────────────────────────────────

def forecast_footfall(
    historical_counts: List[float],
    historical_dates: List[str] | None = None,
    n_days: int = 7,
) -> dict:
    """
    Forecast footfall for the next `n_days` days.

    Args:
        historical_counts: List of daily footfall counts (most-recent last).
        historical_dates:  ISO date strings aligned with historical_counts (optional).
        n_days:            Number of future days to forecast.

    Returns:
        {
            "forecast": [<float>, ...],  # n_days values
            "method": "holt_winters" | "prophet",
            "trend": "up" | "down" | "stable",
            "confidence_note": str,
        }
    """
    if not historical_counts:
        return {"forecast": [0.0] * n_days, "method": "none", "trend": "stable", "confidence_note": "No data"}

    preds: List[float] | None = None
    method = "holt_winters"

    if historical_dates and len(historical_dates) == len(historical_counts):
        preds = _try_prophet(historical_dates, historical_counts, n_days)
        if preds:
            method = "prophet"

    if preds is None:
        preds = holt_winters(historical_counts, n_pred=n_days)

    # Trend direction
    last_avg = np.mean(historical_counts[-7:]) if len(historical_counts) >= 7 else np.mean(historical_counts)
    pred_avg = np.mean(preds)
    pct_change = (pred_avg - last_avg) / (last_avg + 1e-9)
    if pct_change > 0.05:
        trend = "up"
    elif pct_change < -0.05:
        trend = "down"
    else:
        trend = "stable"

    return {
        "forecast": preds,
        "method": method,
        "trend": trend,
        "trend_pct": round(pct_change * 100, 1),
        "confidence_note": "Holt-Winters seasonal model (7-day cycle)" if method == "holt_winters" else "Prophet weekly seasonal model",
    }
