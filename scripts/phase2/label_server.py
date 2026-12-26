"""Phase 2 labelling screen: the model pre-fills boxes, counts and events; a person confirms or corrects them.

Runs on this PC only (127.0.0.1); footage and labels never leave local/eval. Only confirmed labels are scored:
a frame counts once "Confirm frame" is pressed, counts once "Confirm counts" is pressed, and events once every
model event has a verdict and "Events reviewed" is pressed.

    python scripts/phase2/label_server.py            # then open http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from flask import Flask, abort, jsonify, request, send_file

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.phase2.evalstore import EvalStore, EvalStoreError, check_clip_id  # noqa: E402

LABEL_SCHEMA = 1
BOX_LABELS = ("person", "car", "truck", "bus", "motorcycle", "bicycle")
VERDICTS = ("correct", "wrong", "unsure", "missed")
# Crossings are checked as counts, not one by one; camera notices (dark, blurred, moved) are not detections
# and are measured from the owner's ratings in the live run instead.
NOT_REVIEWED_AS_EVENTS = {"line_cross", "camera_dark_blocked", "camera_blurred", "camera_moved"}
UI_FILE = Path(__file__).with_name("label_ui.html")


def initial_labels(entry: dict[str, Any], pred: dict[str, Any]) -> dict[str, Any]:
    """Labels pre-filled from the model; nothing is confirmed until a person says so."""
    frames = {}
    for i in pred.get("label_frames") or []:
        f = pred["frames"].get(str(i)) or {"boxes": []}
        frames[str(i)] = {"confirmed": False, "boxes": [
            {"label": b["label"], "box": b["box"], "origin": "model"} for b in f["boxes"] if b["label"] in BOX_LABELS]}
    lines = {}
    for z in entry.get("zones") or []:
        if z.get("type") == "line":
            got = (pred.get("counts") or {}).get(str(z.get("id"))) or {}
            lines[str(z.get("id"))] = {"name": z.get("name"), "in": int(got.get("in", 0)), "out": int(got.get("out", 0)),
                                       "model_in": int(got.get("in", 0)), "model_out": int(got.get("out", 0))}
    events = [{"t": e["t"], "frame": e["frame"], "type": e["type"], "zone_id": e.get("zone_id"),
               "source": "model", "verdict": None}
              for e in pred.get("events") or [] if e["type"] not in NOT_REVIEWED_AS_EVENTS]
    return {"schema": LABEL_SCHEMA, "clip_id": entry["id"], "labeller": None, "updated_at": None,
            "frames": frames, "counts": {"confirmed": False, "lines": lines},
            "events": events, "events_confirmed": False,
            "conditions": {"light": (entry.get("conditions") or {}).get("light"), "busy": None}}


def _num(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise ValueError("expected a number")
    return float(v)


def validate_labels(data: Any, entry: dict[str, Any], pred: dict[str, Any]) -> dict[str, Any]:
    """Check and clean labels sent by the screen. Raises ValueError with a plain message."""
    if not isinstance(data, dict):
        raise ValueError("labels must be an object")
    labeller = str(data.get("labeller") or "").strip()
    if not labeller or len(labeller) > 60:
        raise ValueError("type your name (who labelled this) before saving")
    n_frames = len(pred.get("frames") or {})
    frames = {}
    for key, f in (data.get("frames") or {}).items():
        if not str(key).isdigit() or int(key) >= n_frames:
            raise ValueError(f"unknown frame {key}")
        boxes = []
        for b in f.get("boxes") or []:
            box = [_num(x) for x in b.get("box") or []]
            if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
                raise ValueError(f"bad box on frame {key}")
            if b.get("label") not in BOX_LABELS or b.get("origin") not in ("model", "person"):
                raise ValueError(f"bad box label or origin on frame {key}")
            boxes.append({"label": b["label"], "box": [round(x, 4) for x in box], "origin": b["origin"]})
        frames[str(int(key))] = {"confirmed": bool(f.get("confirmed")), "boxes": boxes}
    counts_in = data.get("counts") or {}
    known_lines = {str(z.get("id")) for z in entry.get("zones") or [] if z.get("type") == "line"}
    lines = {}
    for zid, c in (counts_in.get("lines") or {}).items():
        if zid not in known_lines:
            raise ValueError(f"unknown counting line {zid}")
        vals = {k: int(_num(c.get(k, 0))) for k in ("in", "out", "model_in", "model_out")}
        if min(vals.values()) < 0:
            raise ValueError("counts cannot be negative")
        lines[zid] = {"name": c.get("name"), **vals}
    events = []
    for e in data.get("events") or []:
        verdict, source = e.get("verdict"), e.get("source")
        if verdict not in VERDICTS + (None,) or source not in ("model", "person"):
            raise ValueError("bad event verdict or source")
        if source == "person" and verdict != "missed":
            raise ValueError("an event added by a person is a missed event")
        if source == "model" and verdict == "missed":
            raise ValueError("a model event cannot be 'missed'")
        t = _num(e.get("t"))
        if t < 0:
            raise ValueError("event time cannot be negative")
        events.append({"t": round(t, 3), "frame": e.get("frame"), "type": str(e.get("type") or "")[:48],
                       "zone_id": e.get("zone_id"), "source": source, "verdict": verdict})
    events_confirmed = bool(data.get("events_confirmed"))
    if events_confirmed and any(e["source"] == "model" and e["verdict"] is None for e in events):
        raise ValueError("give every model event a verdict before marking events reviewed")
    cond = data.get("conditions") or {}
    if cond.get("light") not in ("day", "night", None) or cond.get("busy") not in ("busy", "quiet", None):
        raise ValueError("bad conditions")
    return {"schema": LABEL_SCHEMA, "clip_id": entry["id"], "labeller": labeller,
            "updated_at": datetime.now(timezone.utc).isoformat(), "frames": frames,
            "counts": {"confirmed": bool(counts_in.get("confirmed")) and bool(lines), "lines": lines},
            "events": events, "events_confirmed": events_confirmed,
            "conditions": {"light": cond.get("light"), "busy": cond.get("busy")}}


def progress(labels: Optional[dict[str, Any]], pred: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not pred:
        return {"predicted": False}
    labels = labels or {}
    model_events = [e for e in labels.get("events") or [] if e.get("source") == "model"]
    return {"predicted": True, "frames_total": len(pred.get("label_frames") or []),
            "frames_confirmed": sum(1 for f in (labels.get("frames") or {}).values() if f.get("confirmed")),
            "counts_confirmed": bool((labels.get("counts") or {}).get("confirmed")),
            "events_total": len(model_events), "events_reviewed": sum(1 for e in model_events if e.get("verdict")),
            "events_confirmed": bool(labels.get("events_confirmed"))}


def create_app(store: EvalStore, port: int) -> Flask:
    app = Flask(__name__)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.before_request
    def only_this_pc():
        # blocks DNS-rebinding pages from reading footage through the local port
        if request.host not in allowed_hosts:
            abort(403)

    def _entry_and_pred(clip_id: str):
        try:
            entry = store.clip(clip_id)
        except EvalStoreError:
            abort(404)
        return entry, store.predictions(clip_id)

    @app.get("/")
    def index():
        return send_file(UI_FILE, mimetype="text/html")

    @app.get("/api/clips")
    def clips():
        return jsonify([{"id": c["id"], "camera": c["camera"], "recorded_at": c["recorded_at"], "source": c["source"],
                         "conditions": c.get("conditions"),
                         "progress": progress(store.labels(c["id"]), store.predictions(c["id"]))}
                        for c in store.clips()])

    @app.get("/api/clips/<clip_id>")
    def clip(clip_id: str):
        entry, pred = _entry_and_pred(clip_id)
        if not pred:
            return jsonify({"error": "run predict_clips.py on this clip first"}), 409
        labels = store.labels(clip_id) or initial_labels(entry, pred)
        frames = [{"index": int(k), "t": v["t"]} for k, v in sorted(pred["frames"].items(), key=lambda kv: int(kv[0]))]
        return jsonify({"clip": {k: entry.get(k) for k in ("id", "camera", "recorded_at", "source", "conditions",
                                                           "duration_s", "width", "height")},
                        "zones": [{"id": z.get("id"), "name": z.get("name"), "type": z.get("type"),
                                   "polygon": z.get("polygon_json") or []} for z in entry.get("zones") or []],
                        "frames": frames, "label_frames": pred.get("label_frames") or [],
                        "model": pred.get("model"), "labels": labels, "box_labels": list(BOX_LABELS)})

    @app.get("/frames/<clip_id>/<int:index>.jpg")
    def frame(clip_id: str, index: int):
        path = store.frame_path(check_clip_id(clip_id), index)
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="image/jpeg", max_age=3600)

    @app.post("/api/clips/<clip_id>/labels")
    def save(clip_id: str):
        entry, pred = _entry_and_pred(clip_id)
        if not pred:
            return jsonify({"error": "no predictions for this clip"}), 409
        try:
            clean = validate_labels(request.get_json(silent=True), entry, pred)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        store.save_labels(clip_id, clean)
        return jsonify({"saved": True, "progress": progress(clean, pred)})

    return app


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--eval-dir", default=None)
    args = ap.parse_args(argv)
    store = EvalStore(args.eval_dir)
    print(f"Labelling screen: http://127.0.0.1:{args.port}  (footage stays in {store.root})")
    create_app(store, args.port).run(host="127.0.0.1", port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
