"""Heat-map / crowd-density analyser.

Builds a spatial density map from a list of bounding-box detections
across multiple frames.  Returns a compressed base64 PNG heat-map image
and per-zone hotspot stats.

Usage::

    from edge_core.heatmap import build_heatmap
    result = build_heatmap(detections, frame_width=1920, frame_height=1080)
"""

from __future__ import annotations

import base64
import io
import math
from typing import List

import numpy as np


def _gaussian_kernel(size: int = 51, sigma: float = 20.0) -> np.ndarray:
    """Create a 2-D Gaussian kernel."""
    ax = np.linspace(-(size // 2), size // 2, size)
    xx, yy = np.meshgrid(ax, ax)
    kernel = np.exp(-(xx ** 2 + yy ** 2) / (2 * sigma ** 2))
    return kernel / kernel.max()


def _apply_gaussian(density: np.ndarray, cx: int, cy: int, kernel: np.ndarray) -> None:
    """Add a Gaussian blob to the density map at (cx, cy) in-place."""
    h, w = density.shape
    kh, kw = kernel.shape
    x0, y0 = cx - kw // 2, cy - kh // 2
    # Clamp to frame
    sx, sy = max(0, -x0), max(0, -y0)
    ex, ey = min(kw, w - x0), min(kh, h - y0)
    dx, dy = max(0, x0), max(0, y0)
    density[dy: dy + (ey - sy), dx: dx + (ex - sx)] += kernel[sy:ey, sx:ex]


def _colorize(density_norm: np.ndarray) -> np.ndarray:
    """
    Map normalised [0,1] density to RGBA heat-map colours.
    Palette: transparent (cool blue) → yellow → red (hot).
    """
    rgba = np.zeros((*density_norm.shape, 4), dtype=np.uint8)
    d = density_norm

    # Blue zone (0–0.25)
    mask_blue = d < 0.25
    rgba[mask_blue, 2] = 255
    rgba[mask_blue, 0] = (d[mask_blue] * 4 * 255).astype(np.uint8)
    rgba[mask_blue, 3] = (d[mask_blue] * 4 * 180).astype(np.uint8)

    # Green zone (0.25–0.5)
    mask_green = (d >= 0.25) & (d < 0.5)
    t = ((d[mask_green] - 0.25) * 4)
    rgba[mask_green, 1] = 255
    rgba[mask_green, 0] = (t * 255).astype(np.uint8)
    rgba[mask_green, 3] = 160

    # Yellow→Red zone (0.5–1.0)
    mask_hot = d >= 0.5
    rgba[mask_hot, 0] = 255
    rgba[mask_hot, 1] = ((1 - (d[mask_hot] - 0.5) * 2) * 255).astype(np.uint8)
    rgba[mask_hot, 3] = 220

    return rgba


def build_heatmap(
    detections: List[dict],
    frame_width: int = 1280,
    frame_height: int = 720,
    output_width: int = 320,
    output_height: int = 180,
    kernel_size: int = 31,
    kernel_sigma: float = 10.0,
) -> dict:
    """
    Build a crowd density heat-map.

    Args:
        detections: List of dicts with keys ``cx``, ``cy`` (or ``x1,y1,x2,y2``).
        frame_width, frame_height: Original frame dimensions.
        output_width, output_height: Downscaled output resolution.
        kernel_size, kernel_sigma: Gaussian blob parameters.

    Returns::

        {
            "heatmap_png_b64": str,     # base64-encoded PNG
            "peak_x": float,            # fraction 0-1
            "peak_y": float,
            "total_detections": int,
            "hotspot_zones": [          # top 3 hotspots
                {"x": float, "y": float, "density": float}, ...
            ],
        }
    """
    density = np.zeros((output_height, output_width), dtype=np.float32)
    kernel = _gaussian_kernel(kernel_size, kernel_sigma)

    for det in detections:
        # Support both cx/cy and bbox formats
        if "cx" in det and "cy" in det:
            ox, oy = float(det["cx"]), float(det["cy"])
        elif "x1" in det and "y1" in det:
            ox = (float(det["x1"]) + float(det["x2"])) / 2
            oy = (float(det["y1"]) + float(det["y2"])) / 2
        else:
            continue
        # Scale to output resolution
        cx = int(ox * output_width / frame_width)
        cy = int(oy * output_height / frame_height)
        _apply_gaussian(density, cx, cy, kernel)

    max_val = density.max() or 1.0
    density_norm = density / max_val

    # Find peak
    peak_flat = density_norm.argmax()
    peak_y_px, peak_x_px = divmod(int(peak_flat), output_width)
    peak_x = round(peak_x_px / output_width, 3)
    peak_y = round(peak_y_px / output_height, 3)

    # Top-3 hotspot zones (naive local maxima via grid partition)
    hotspots = []
    for gy in range(3):
        for gx in range(3):
            r0, r1 = gy * output_height // 3, (gy + 1) * output_height // 3
            c0, c1 = gx * output_width // 3, (gx + 1) * output_width // 3
            block = density_norm[r0:r1, c0:c1]
            hotspots.append({
                "x": round((c0 + c1) / 2 / output_width, 3),
                "y": round((r0 + r1) / 2 / output_height, 3),
                "density": round(float(block.mean()), 4),
            })
    hotspots.sort(key=lambda h: -h["density"])
    top3 = hotspots[:3]

    # Encode PNG
    rgba = _colorize(density_norm)
    try:
        from PIL import Image  # type: ignore
        img = Image.fromarray(rgba, "RGBA")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_b64 = base64.b64encode(buf.getvalue()).decode()
    except ImportError:
        # Minimal PNG encoder (1×1 placeholder) if PIL not available
        png_b64 = ""

    return {
        "heatmap_png_b64": png_b64,
        "peak_x": peak_x,
        "peak_y": peak_y,
        "total_detections": len(detections),
        "hotspot_zones": top3,
    }
