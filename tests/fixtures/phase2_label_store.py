"""Build a throwaway Phase 2 store for testing the labelling screen: one synthetic clip (a bright rectangle that
crosses a counting line at night), with "predictions" from a stand-in detector. Test data only, not footage.

    python tests/fixtures/phase2_label_store.py <empty folder outside the repo>
"""

import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.phase2 import predict_clips  # noqa: E402
from scripts.phase2.evalstore import EvalStore  # noqa: E402

ZONES = [
    {"id": 1, "name": "Door line", "type": "line", "polygon_json": [{"x": 0.5, "y": 0.0}, {"x": 0.5, "y": 1.0}]},
    {"id": 2, "name": "Stock room", "type": "after_hours", "schedule_json": {"always": False, "start_hour": 22, "end_hour": 6},
     "polygon_json": [{"x": 0.6, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, {"x": 0.6, "y": 1.0}]},
]


class StandInDetector:
    def detect(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        ys, xs = np.nonzero(gray > 180)
        if len(xs) == 0:
            return []
        h, w = gray.shape
        return [{"label": "person", "confidence": 0.9,
                 "bbox": [round(xs.min() / w, 4), round(ys.min() / h, 4), round((xs.max() + 1) / w, 4), round((ys.max() + 1) / h, 4)]}]


def build(root: Path) -> str:
    store = EvalStore(root)
    clip_id = "door_test_clip"
    path = store.footage_path("Door", clip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h, frames = 320, 240, 60
    yy, xx = np.mgrid[0:h, 0:w]
    background = (60 + 60 * (((xx // 8) + (yy // 8)) % 2)).astype(np.uint8)
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (w, h))
    for i in range(frames):
        img = cv2.merge([background] * 3)
        x = int(20 + (w - 70) * i / (frames - 1))
        cv2.rectangle(img, (x, 90), (x + 30, 150), (255, 255, 255), -1)
        out.write(img)
    out.release()
    recorded = datetime.now().astimezone().replace(hour=23, minute=0, second=0, microsecond=0)
    entry = store.add_clip({"id": clip_id, "file": path.relative_to(store.root).as_posix(), "camera": "Door",
                            "recorded_at": recorded.isoformat(), "source": "test_relay",
                            "conditions": {"light": "night"}, "zones": ZONES})
    pred = predict_clips.predict_clip(store, entry, StandInDetector(), model_info={"file": "stand-in (test)"}, label_limit=10)
    store.save_predictions(clip_id, pred)
    return clip_id


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
