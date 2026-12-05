"""Step 2: Real Detection Pipeline, Core 7 Analyzers, Experimental Hazard Analyzers, POS Matching & Capacity Tests."""

import os
import sys
import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE_DIR = os.path.join(ROOT, "edge-agent")
if EDGE_DIR not in sys.path:
    sys.path.insert(0, EDGE_DIR)


def test_core_seven_analyzers_and_cooldown():
    from analyzers import AnalyzerPipeline

    zones = [
        {"id": 1, "name": "Vault", "type": "intrusion", "polygon_json": [{"x": 0.1, "y": 0.1}, {"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.5}, {"x": 0.1, "y": 0.5}]},
        {"id": 2, "name": "Door", "type": "line", "polygon_json": [{"x": 0.5, "y": 0.0}, {"x": 0.5, "y": 1.0}]},
        {"id": 3, "name": "CheckoutQ", "type": "queue", "polygon_json": [{"x": 0.6, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.6}, {"x": 0.6, "y": 0.6}]},
        {"id": 4, "name": "Counter", "type": "counter", "polygon_json": [{"x": 0.0, "y": 0.6}, {"x": 0.3, "y": 0.6}, {"x": 0.3, "y": 0.9}, {"x": 0.0, "y": 0.9}]},
        {"id": 5, "name": "Lobby", "type": "dwell", "polygon_json": [{"x": 0.1, "y": 0.1}, {"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.5}, {"x": 0.1, "y": 0.5}]},
        {"id": 6, "name": "Gate1", "type": "gate", "polygon_json": [{"x": 0.6, "y": 0.6}, {"x": 0.95, "y": 0.6}, {"x": 0.95, "y": 0.95}, {"x": 0.6, "y": 0.95}]},
    ]
    pipe = AnalyzerPipeline(
        site_config={
            "queue_wait": {"max_queue_length": 2, "max_wait_seconds": 10.0, "walkaway_min_seconds": 5.0},
            "counter_staffed": {"unstaffed_alert_seconds": 10.0},
            "dwell_loitering": {"loiter_seconds": 10.0},
            "vehicle_gate": {"gate_dwell_seconds": 10.0},
        },
        cooldown_seconds=5.0,
    )

    frame_ok = np.full((240, 320, 3), 140, dtype=np.uint8)
    tracks_t0 = [
        {"track_id": 1, "label": "person", "confidence": 0.9, "centroid": (0.3, 0.3), "prev_centroid": (0.3, 0.3), "bbox": [0.2, 0.2, 0.4, 0.4]},
        {"track_id": 2, "label": "person", "confidence": 0.9, "centroid": (0.7, 0.3), "prev_centroid": (0.4, 0.3), "bbox": [0.65, 0.2, 0.75, 0.4]},
        {"track_id": 3, "label": "person", "confidence": 0.88, "centroid": (0.8, 0.3), "prev_centroid": (0.8, 0.3), "bbox": [0.75, 0.2, 0.85, 0.4]},
        {"track_id": 4, "label": "car", "confidence": 0.91, "centroid": (0.8, 0.8), "prev_centroid": (0.8, 0.8), "bbox": [0.7, 0.7, 0.9, 0.9]},
    ]

    ev0 = pipe.run(frame_ok, [], tracks_t0, zones, now=100.0)
    types0 = {e["event_type"] for e in ev0}
    assert {"intrusion", "line_cross", "queue_surge", "vehicle_gate_entry"} <= types0

    # At t=115: track 1 loitering, counter unstaffed, vehicle gate dwell, track 2 walked away from queue
    tracks_t1 = [
        {"track_id": 1, "label": "person", "confidence": 0.9, "centroid": (0.3, 0.3), "prev_centroid": (0.3, 0.3), "bbox": [0.2, 0.2, 0.4, 0.4]},
        {"track_id": 3, "label": "person", "confidence": 0.88, "centroid": (0.8, 0.3), "prev_centroid": (0.8, 0.3), "bbox": [0.75, 0.2, 0.85, 0.4]},
        {"track_id": 4, "label": "car", "confidence": 0.91, "centroid": (0.8, 0.8), "prev_centroid": (0.8, 0.8), "bbox": [0.7, 0.7, 0.9, 0.9]},
    ]
    dark_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    ev1 = pipe.run(dark_frame, [], tracks_t1, zones, now=115.0)
    types1 = {e["event_type"] for e in ev1}
    assert {"loitering", "counter_unstaffed", "vehicle_gate_dwell", "queue_walkaway", "camera_dark_blocked"} <= types1


def test_experimental_analyzers_opt_in_only():
    from analyzers import AnalyzerPipeline

    fire_frame = np.full((240, 320, 3), (0, 140, 255), dtype=np.uint8)
    fall_track = [{"track_id": 9, "label": "person", "confidence": 0.9, "centroid": (0.5, 0.7), "prev_centroid": (0.5, 0.7), "bbox": [0.2, 0.6, 0.8, 0.85]}]

    pipe_default = AnalyzerPipeline()
    default_types = {e["event_type"] for e in pipe_default.run(fire_frame, [], fall_track, [], now=10.0)}
    assert not any(t.endswith("_experimental") for t in default_types)

    pipe_exp = AnalyzerPipeline(enable_experimental=["fire_smoke", "fall_assistive", "spill", "ppe"])
    ev = pipe_exp.run(fire_frame, [{"label": "hardhat_off", "confidence": 0.8}], fall_track, [], now=10.0)
    etypes = {e["event_type"] for e in ev}
    assert {"fire_smoke_experimental", "fall_assistive_experimental", "spill_experimental", "ppe_violation_experimental"} <= etypes


def test_pos_matching_human_review_only():
    from edge_core.pos_matching import match_pos_with_counter_activity, parse_pos_csv

    csv_text = "receipt_id,timestamp_sec,amount,event_kind\nINV-1,100.0,450.0,sale\nINV-2,500.0,1200.0,refund\n"
    pos = parse_pos_csv(csv_text)
    activity = [{"timestamp_sec": 105.0, "counter_staffed": True}, {"timestamp_sec": 502.0, "counter_staffed": False}]
    res = match_pos_with_counter_activity(pos, activity, tolerance_seconds=30.0)
    assert res["matched_count"] == 1
    assert res["review_required_count"] == 1
    assert res["review_items"][0]["receipt_id"] == "INV-2"
    assert res["review_items"][0]["status"] == "needs_human_review"


def test_measure_capacity_on_real_video():
    from detector import OnnxDetector

    cap = cv2.VideoCapture(os.path.join(ROOT, "samples", "test.mp4"))
    frames = []
    while len(frames) < 5 and cap.isOpened():
        ok, fr = cap.read()
        if not ok or fr is None:
            break
        frames.append(fr)
    cap.release()
    assert len(frames) >= 1

    det_nano = OnnxDetector(os.path.join(EDGE_DIR, "models", "yolox_nano.onnx"), conf_threshold=0.35, model_variant="nano")
    cap_nano = det_nano.measure_capacity(frames, target_fps_per_stream=5.0)
    assert cap_nano["frames"] == len(frames)
    assert cap_nano["measured_fps"] > 0
