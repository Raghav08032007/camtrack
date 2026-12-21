"""Unit tests for edge-agent zone geometry and the test-only contour detector."""

import importlib.util
from pathlib import Path
import cv2
import numpy as np


def _load_edge_module(name: str, filename: str):
    path = Path("edge-agent") / filename
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


zones_mod = _load_edge_module("edge_zones", "zones.py")
det_mod = _load_edge_module("edge_detector", "detector.py")


def test_point_in_polygon():
    square = [
        {"x": 0.2, "y": 0.2},
        {"x": 0.8, "y": 0.2},
        {"x": 0.8, "y": 0.8},
        {"x": 0.2, "y": 0.8},
    ]
    assert zones_mod.point_in_polygon(0.5, 0.5, square) is True
    assert zones_mod.point_in_polygon(0.1, 0.5, square) is False
    assert zones_mod.point_in_polygon(0.9, 0.9, square) is False


def test_line_crossing():
    line = [{"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.9}]
    assert zones_mod.crossed_line((0.3, 0.5), (0.7, 0.5), line) is True
    assert zones_mod.crossed_line((0.2, 0.5), (0.4, 0.5), line) is False


def test_mock_detector_interface():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    mask = np.zeros((240, 320), dtype=np.uint8)
    cv2.rectangle(mask, (80, 60), (160, 180), 255, -1)

    from tests.fixtures.contour_detector import MockDetector

    det = MockDetector()
    out = det.detect(frame, motion_mask=mask)
    assert len(out) == 1
    assert out[0]["label"] == "person"
    assert 0.0 <= out[0]["confidence"] <= 1.0
    assert len(out[0]["bbox"]) == 4
