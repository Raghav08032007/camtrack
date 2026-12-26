"""Phase 2 tools: evaluation store, replaying clips through the agent's tracker and analyzers, the labelling
screen's API, scoring and status gates.

These are unit tests on synthetic clips (a bright rectangle that crosses a counting line, "detected" by a stand-in
detector). They prove the tools are wired correctly; they say nothing about the model's accuracy.
"""

import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml

from scripts.phase2 import gates, label_server, predict_clips, score
from scripts.phase2.evalstore import REPO, EvalStore, EvalStoreError, ensure_not_committable, validate_entry

LINE = {"id": 1, "name": "Door line", "type": "line", "polygon_json": [{"x": 0.5, "y": 0.0}, {"x": 0.5, "y": 1.0}]}
NIGHT_ZONE = {"id": 2, "name": "Stock room", "type": "after_hours",
              "schedule_json": {"always": False, "start_hour": 22, "end_hour": 6},
              "polygon_json": [{"x": 0.6, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, {"x": 0.6, "y": 1.0}]}


class BlobDetector:
    """Test stand-in for the ONNX model: reports the one bright rectangle drawn into the synthetic clip."""

    def detect(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        ys, xs = np.nonzero(gray > 180)
        if len(xs) == 0:
            return []
        h, w = gray.shape
        return [{"label": "person", "confidence": 0.9,
                 "bbox": [round(xs.min() / w, 4), round(ys.min() / h, 4), round((xs.max() + 1) / w, 4), round((ys.max() + 1) / h, 4)]}]


def _write_clip(path: Path, frames=60, fps=10.0, size=(320, 240)):
    """A 30x60 white rectangle moving left to right over a still, textured, mid-grey picture
    (bright and sharp enough that the camera-health checks rightly stay quiet)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    background = (60 + 60 * (((xx // 8) + (yy // 8)) % 2)).astype(np.uint8)   # 8-px checkerboard, 60/120
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(frames):
        img = cv2.merge([background] * 3)
        x = int(20 + (w - 70) * i / (frames - 1))
        cv2.rectangle(img, (x, 90), (x + 30, 150), (255, 255, 255), -1)
        out.write(img)
    out.release()


def _store_with_clip(tmp_path, clip_id="door_1", hour=23, source="customer"):
    store = EvalStore(tmp_path / "eval")
    recorded = datetime.now().astimezone().replace(hour=hour, minute=0, second=0, microsecond=0)
    path = store.footage_path("Door", clip_id)
    _write_clip(path)
    entry = store.add_clip({"id": clip_id, "file": path.relative_to(store.root).as_posix(), "camera": "Door",
                            "recorded_at": recorded.isoformat(), "source": source,
                            "permission": "Test owner agreed (unit test)" if source == "customer" else None,
                            "licence": "CC-BY-4.0" if source == "public" else None,
                            "conditions": {"light": "night"}, "zones": [LINE, NIGHT_ZONE]})
    return store, entry


# ---------- store ----------

def test_store_refuses_folders_git_would_commit(tmp_path):
    with pytest.raises(EvalStoreError, match="not git-ignored"):
        EvalStore(REPO / "tests" / "_eval_here_would_be_committed")
    assert not (REPO / "tests" / "_eval_here_would_be_committed").exists()
    ensure_not_committable(REPO / "local" / "eval")      # git-ignored: fine
    ensure_not_committable(tmp_path / "eval")            # outside the repository: fine


def test_customer_footage_needs_permission_and_public_footage_needs_a_licence(tmp_path):
    base = {"id": "c1", "file": "footage/x.mp4", "camera": "Door", "recorded_at": "2026-12-24T10:00:00+05:30"}
    with pytest.raises(EvalStoreError, match="permission"):
        validate_entry({**base, "source": "customer"})
    with pytest.raises(EvalStoreError, match="licence"):
        validate_entry({**base, "source": "public"})
    with pytest.raises(EvalStoreError, match="bad clip id"):
        validate_entry({**base, "id": "../x", "source": "test_relay"})
    validate_entry({**base, "source": "customer", "permission": "Owner agreed 2026-12-24"})
    store = EvalStore(tmp_path / "eval")
    with pytest.raises(EvalStoreError, match="not found"):
        store.add_clip({**base, "source": "test_relay"})


# ---------- replay ----------

def test_replay_uses_the_agents_sampling_tracker_analyzers_and_the_recording_clock(tmp_path):
    store, entry = _store_with_clip(tmp_path, hour=23)
    pred = predict_clips.predict_clip(store, entry, BlobDetector(), model_info={"file": "stand-in"}, label_limit=10)
    # 60 frames at 10 fps, sampled 5 per second -> 30 frames, 0.2 s apart
    assert len(pred["frames"]) == 30
    assert [pred["frames"][str(i)]["t"] for i in range(3)] == [0.0, 0.2, 0.4]
    # the rectangle crosses the line once, left to right ("in" by the analyzer's side rule)
    assert pred["counts"] == {"1": {"in": 1, "out": 0}}
    kinds = [e["type"] for e in pred["events"]]
    assert sorted(kinds) == ["after_hours", "line_cross"]  # recorded at 23:00, zone active 22-06; then cooldown
    assert store.frame_path(entry["id"], 29).exists()
    assert len(pred["label_frames"]) >= 10 and all(0 <= i < 30 for i in pred["label_frames"])
    assert pred["latency"]["detect_ms"]["n"] == 30


def test_replay_of_a_daytime_recording_does_not_fire_a_night_only_zone(tmp_path):
    store, entry = _store_with_clip(tmp_path, hour=12)
    pred = predict_clips.predict_clip(store, entry, BlobDetector(), model_info={"file": "stand-in"})
    assert [e["type"] for e in pred["events"]] == ["line_cross"]


def test_label_frames_are_spread_out_and_include_event_frames():
    assert predict_clips.pick_label_frames(100, [57], 10) == [0, 10, 20, 30, 40, 50, 57, 60, 70, 80, 90]
    assert predict_clips.pick_label_frames(5, [], 10) == [0, 1, 2, 3, 4]
    assert predict_clips.pick_label_frames(0, [3], 10) == []


# ---------- labelling screen ----------

@pytest.fixture()
def labelled_store(tmp_path):
    store, entry = _store_with_clip(tmp_path, hour=23)
    pred = predict_clips.predict_clip(store, entry, BlobDetector(), model_info={"file": "stand-in"}, label_limit=10)
    store.save_predictions(entry["id"], pred)
    return store, entry, pred


def test_labelling_screen_prefills_from_the_model_and_saves_only_what_a_person_confirms(labelled_store):
    store, entry, pred = labelled_store
    client = label_server.create_app(store, 8765).test_client()
    host = {"Host": "127.0.0.1:8765"}
    assert client.get("/api/clips", headers={"Host": "evil.example:8765"}).status_code == 403
    listing = client.get("/api/clips", headers=host).get_json()
    assert listing[0]["progress"]["frames_confirmed"] == 0
    data = client.get(f"/api/clips/{entry['id']}", headers=host).get_json()
    labels = data["labels"]
    first = str(pred["label_frames"][0])
    assert labels["frames"][first]["confirmed"] is False
    assert all(b["origin"] == "model" for f in labels["frames"].values() for b in f["boxes"])
    assert labels["counts"]["lines"]["1"] == {"name": "Door line", "in": 1, "out": 0, "model_in": 1, "model_out": 0}
    assert [e["type"] for e in labels["events"]] == ["after_hours"]   # crossings are checked as counts
    assert client.get(f"/frames/{entry['id']}/{first}.jpg", headers=host).status_code == 200

    url = f"/api/clips/{entry['id']}/labels"
    assert client.post(url, headers=host, json=labels).status_code == 400            # no labeller name
    labels["labeller"] = "Test labeller"
    labels["frames"][first]["confirmed"] = True
    labels["frames"][first]["boxes"].append({"label": "person", "box": [0.1, 0.1, 0.2, 0.3], "origin": "person"})
    labels["counts"]["confirmed"] = True
    labels["events"][0]["verdict"] = "correct"
    labels["events"].append({"t": 2.0, "frame": 10, "type": "loitering", "zone_id": None, "source": "person", "verdict": "missed"})
    labels["events_confirmed"] = True
    saved = client.post(url, headers=host, json=labels)
    assert saved.status_code == 200, saved.get_json()
    p = saved.get_json()["progress"]
    assert (p["frames_confirmed"], p["counts_confirmed"], p["events_reviewed"], p["events_confirmed"]) == (1, True, 1, True)
    on_disk = store.labels(entry["id"])
    assert on_disk["labeller"] == "Test labeller" and on_disk["frames"][first]["boxes"][-1]["origin"] == "person"


@pytest.mark.parametrize("breakage, message", [
    (lambda lab: lab["frames"].__setitem__("999", {"confirmed": True, "boxes": []}), "unknown frame"),
    (lambda lab: lab["frames"][next(iter(lab["frames"]))]["boxes"].append(
        {"label": "person", "box": [0.5, 0.5, 0.4, 0.6], "origin": "person"}), "bad box"),
    (lambda lab: lab.update(events_confirmed=True), "every model event"),
    (lambda lab: lab["events"].append({"t": 1, "frame": 1, "type": "x", "source": "person", "verdict": "correct"}), "missed event"),
    (lambda lab: lab["counts"]["lines"]["1"].update({"in": -1}), "negative"),
])
def test_labelling_screen_rejects_broken_labels(labelled_store, breakage, message):
    store, entry, pred = labelled_store
    labels = label_server.initial_labels(entry, pred)
    labels["labeller"] = "Test labeller"
    breakage(labels)
    with pytest.raises(ValueError, match=message):
        label_server.validate_labels(labels, entry, pred)


# ---------- scoring and gates ----------

def test_score_counts_only_confirmed_labels_and_keeps_sources_apart(labelled_store, tmp_path):
    store, entry, pred = labelled_store
    labels = label_server.initial_labels(entry, pred)
    frames = sorted(labels["frames"], key=int)
    for k in frames[:2]:                      # two confirmed frames: the model's box kept on one, removed on the other
        labels["frames"][k]["confirmed"] = True
    labels["frames"][frames[1]]["boxes"] = []
    labels["frames"][frames[0]]["boxes"].append({"label": "person", "box": [0.0, 0.0, 0.05, 0.1], "origin": "person"})
    labels["counts"] = {"confirmed": True, "lines": {"1": {"name": "Door line", "in": 2, "out": 0, "model_in": 1, "model_out": 0}}}
    labels["events"][0]["verdict"] = "wrong"
    labels["events_confirmed"] = True
    labels["labeller"] = "Test labeller"
    store.save_labels(entry["id"], label_server.validate_labels(labels, entry, pred))

    result = score.score_store(store)
    cust = result["by_source"]["customer"]
    has_box = [bool(pred["frames"][k]["boxes"]) for k in frames[:2]]
    assert has_box == [True, True]           # the stand-in found the rectangle on both frames
    # frame A: model box matches the kept box (tp 1) + a missed object (fn 1); frame B: model box was wrong (fp 1)
    assert cust["detection"]["person"] == {"label": "person", "frames": 2, "objects": 2, "tp": 1, "fp": 1, "fn": 1,
                                           "precision": 0.5, "recall": 0.5}
    assert cust["counting"] == {"clips": 1, "true_crossings": 2, "abs_error_total": 1,
                                "mean_abs_error_per_clip": 1.0, "relative_error": 0.5}
    zf = cust["features"]["zones_and_line_cross"]
    assert (zf["wrong"], zf["rated_events"], zf["event_precision"]) == (1, 1, 0.0)
    assert result["by_source"]["public"]["clips"] == 0 and result["by_source"]["test_relay"]["clips"] == 0


def test_gates_follow_the_plan_and_only_customer_footage_counts():
    features = yaml.safe_load((REPO / "features.yaml").read_text(encoding="utf-8"))["features"]
    zones = next(f for f in features if f["id"] == "zones_and_line_cross")
    zones = {**zones, "test_evidence": "tests/x.py, frontend/e2e/phase2-zones.spec.js"}
    feats = [zones if f["id"] == "zones_and_line_cross" else f for f in features]
    accuracy = {"by_source": {
        "customer": {"features": {
            "zones_and_line_cross": {"event_precision": 0.9, "rated_events": 60, "counting": {"clips": 12}},
            "operational_service_monitor": {"event_precision": 0.95, "rated_events": 40}}},
        "public": {"features": {"fall_hint_assistive": {"event_precision": 0.99, "rated_events": 500}}}}}
    live = {"cameras": [{"gate_ready": True, "online_hours": 30.0, "by_type": {"intrusion": {"rated_wrong": 2}}},
                        {"gate_ready": False, "online_hours": 3.0, "by_type": {"intrusion": {"rated_wrong": 9}}}]}
    e2e = gates.e2e_results({"suites": [{"file": "phase2-zones.spec.js", "specs": [{"ok": True}, {"ok": True}]}]})
    rows = {r["id"]: r for r in gates.recommend(feats, accuracy, live, e2e)}
    z = rows["zones_and_line_cross"]
    # passes REAL on precision, 1.6 false alerts/day (2 wrong in 30 h) and E2E, but counting has no agreed limit
    assert (z["recommended"], z["false_alerts_per_day"], z["live_hours"]) == ("BETA", 1.6, 30.0)
    assert any("counting-error limit" in r for r in z["reasons"])
    assert rows["operational_service_monitor"]["recommended"] == "EXPERIMENTAL"       # 40 of 50 rated events
    assert rows["fall_hint_assistive"]["recommended"] == "EXPERIMENTAL"               # public numbers never count
    assert rows["multi_tenant_auth_rbac"]["recommended"] == "EXPERIMENTAL"
    assert "software feature" in rows["multi_tenant_auth_rbac"]["reasons"][0]
    assert rows["face_recognition_reid"]["recommended"] == "NOT_FEASIBLE"


def test_gate_status_lines_are_rewritten_in_place():
    text = (REPO / "features.yaml").read_text(encoding="utf-8")
    new = gates.set_status(text, "zones_and_line_cross", "BETA")
    before, after = yaml.safe_load(text)["features"], yaml.safe_load(new)["features"]
    changed = [a["id"] for b, a in zip(before, after) if a != b]
    assert changed == ["zones_and_line_cross"]
    assert next(a for a in after if a["id"] == "zones_and_line_cross")["status"] == "BETA"
    assert new.count("\n") == text.count("\n") and "# Statuses:" in new
    with pytest.raises(ValueError):
        gates.set_status(text, "no_such_feature", "BETA")


def test_score_cli_writes_numbers_only_where_asked(labelled_store, tmp_path):
    store, _, _ = labelled_store
    out = tmp_path / "acc.json"
    assert score.main(["--eval-dir", str(store.root), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["by_source"]["customer"]["clips_labelled"] == 0      # predictions but no labels yet
    assert data["by_source"]["customer"]["features"]["zones_and_line_cross"]["event_precision"] is None
