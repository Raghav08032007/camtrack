"""Phase 2 accuracy math: every expected number below is worked out by hand."""

from edge_core.accuracy import (
    MIN_CONFIRMED,
    counting_error,
    detection_scores,
    event_scores,
    false_alerts_per_day,
    gate_status,
    iou,
    percentile,
)

A = [0.1, 0.1, 0.3, 0.5]


def _p(box, conf=0.9, label="person"):
    return {"label": label, "conf": conf, "box": box}


def _t(box, label="person"):
    return {"label": label, "box": box}


def test_iou():
    assert iou([0, 0, 1, 1], [0, 0, 1, 1]) == 1.0
    assert iou([0, 0, 0.5, 1], [0.5, 0, 1, 1]) == 0.0
    assert abs(iou([0, 0, 1, 1], [0.5, 0, 1.5, 1]) - 0.5 / 1.5) < 1e-9


def test_detection_scores_use_only_confirmed_frames():
    pred = {
        "0": [_p(A), _p([0.6, 0.1, 0.8, 0.5], 0.6)],  # one hit, one false positive
        "1": [_p(A)],  # hit (IoU 0.905 with the label below)
        "2": [_p([0, 0, 1, 1])],  # frame not confirmed: ignored
    }
    labels = {
        "0": {"confirmed": True, "boxes": [_t(A), _t([0.4, 0.6, 0.5, 0.9])]},  # second box missed
        "1": {"confirmed": True, "boxes": [_t([0.11, 0.1, 0.31, 0.5])]},
        "2": {"confirmed": False, "boxes": []},
    }
    s = detection_scores(pred, labels, "person")
    assert (s["frames"], s["tp"], s["fp"], s["fn"], s["objects"]) == (2, 2, 1, 1, 3)
    assert s["precision"] == round(2 / 3, 4) and s["recall"] == round(2 / 3, 4)


def test_a_duplicate_box_on_one_person_counts_once_and_labels_do_not_mix():
    pred = {"0": [_p(A, 0.9), _p([0.1, 0.1, 0.3, 0.52], 0.8), _p(A, 0.9, label="vehicle")]}
    labels = {"0": {"confirmed": True, "boxes": [_t(A)]}}
    s = detection_scores(pred, labels, "person")
    assert (s["tp"], s["fp"], s["fn"]) == (1, 1, 0)
    v = detection_scores(pred, labels, "vehicle")
    assert (v["tp"], v["fp"], v["fn"]) == (0, 1, 0)


def test_confidence_floor_drops_weak_boxes():
    pred = {"0": [_p(A, 0.3)]}
    labels = {"0": {"confirmed": True, "boxes": [_t(A)]}}
    assert detection_scores(pred, labels, "person", conf_min=0.35)["fn"] == 1


def test_no_confirmed_data_gives_no_number_never_zero_or_hundred():
    assert detection_scores({"0": [_p(A)]}, {"0": {"confirmed": False}}, "person")["precision"] is None
    assert counting_error([{"pred_in": 1, "pred_out": 0, "true_in": 0, "true_out": 0, "confirmed": False}])["relative_error"] is None
    assert event_scores([{"type": "intrusion", "verdict": "unsure"}])["intrusion"]["precision"] is None
    assert false_alerts_per_day(3, 0.0) is None
    assert percentile([], 95) is None


def test_counting_error():
    c = counting_error([
        {"pred_in": 5, "pred_out": 2, "true_in": 6, "true_out": 2, "confirmed": True},
        {"pred_in": 0, "pred_out": 1, "true_in": 0, "true_out": 0, "confirmed": True},
    ])
    assert (c["clips"], c["abs_error_total"], c["true_crossings"]) == (2, 2, 8)
    assert c["relative_error"] == 0.25 and c["mean_abs_error_per_clip"] == 1.0


def test_event_scores():
    v = ([{"type": "intrusion", "verdict": "correct"}] * 8 + [{"type": "intrusion", "verdict": "wrong"}] * 2
         + [{"type": "intrusion", "verdict": "missed"}] * 2 + [{"type": "intrusion", "verdict": "unsure"}])
    s = event_scores(v)["intrusion"]
    assert (s["correct"], s["wrong"], s["missed"], s["unsure"]) == (8, 2, 2, 1)
    assert s["precision"] == 0.8 and s["recall"] == 0.8


def test_false_alerts_per_day_and_percentiles():
    assert false_alerts_per_day(6, 48.0) == 3.0
    vals = list(range(1, 11))
    assert percentile(vals, 50) == 5.0 and percentile(vals, 95) == 10.0


def test_gates_follow_the_build_plan_and_need_enough_labels():
    m = MIN_CONFIRMED["events"]
    assert gate_status(precision=1.0, confirmed=3, min_confirmed=m)["status"] == "EXPERIMENTAL"  # 3 of 3 is not proof
    assert gate_status(precision=0.69, confirmed=m, min_confirmed=m)["status"] == "EXPERIMENTAL"
    assert gate_status(precision=0.70, confirmed=m, min_confirmed=m)["status"] == "BETA"
    real = dict(precision=0.9, confirmed=m, min_confirmed=m, false_alerts_per_day=4.9, live_hours=24.0, e2e_passed=True)
    assert gate_status(**real)["status"] == "REAL"
    for change in ({"precision": 0.84}, {"false_alerts_per_day": 5.1}, {"false_alerts_per_day": None},
                   {"live_hours": 23.9}, {"e2e_passed": False}):
        g = gate_status(**{**real, **change})
        assert g["status"] == "BETA" and g["reasons"], change
