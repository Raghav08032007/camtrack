"""Phase 2 evaluation store: footage, model predictions, frames and confirmed labels, kept on this PC only.

Layout (default root: local/eval, which is git-ignored):
    manifest.json                 one entry per clip: camera, time, source, permission or licence, conditions, zones
    footage/<camera>/<clip>.mp4   recorded clips (never uploaded)
    predictions/<clip>.json       what the detector, tracker and analyzers produced, frame by frame
    frames/<clip>/<index>.jpg     the sampled frames, for the labelling screen
    labels/<clip>.json            what a person confirmed or corrected; only confirmed labels are scored
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

REPO = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = REPO / "local" / "eval"
SOURCES = ("customer", "public", "test_relay")
_CLIP_ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


class EvalStoreError(ValueError):
    pass


def ensure_not_committable(root: Path) -> None:
    """Refuse a store inside the repository unless git ignores it, so footage can never be committed by mistake."""
    root = root.resolve()
    try:
        root.relative_to(REPO)
    except ValueError:
        return  # outside the repository
    probe = root / "probe.mp4"
    try:
        res = subprocess.run(["git", "check-ignore", "-q", str(probe)], cwd=REPO, capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EvalStoreError(f"cannot confirm git ignores {root} ({type(exc).__name__}); use a folder outside the repo") from exc
    if res.returncode != 0:
        raise EvalStoreError(f"{root} is inside the repository and not git-ignored; footage there could be committed")


def check_clip_id(clip_id: str) -> str:
    if not isinstance(clip_id, str) or not _CLIP_ID.match(clip_id) or clip_id in (".", ".."):
        raise EvalStoreError(f"bad clip id: {clip_id!r}")
    return clip_id


def validate_entry(entry: dict[str, Any]) -> None:
    """Customer footage needs the site owner's permission recorded; public footage needs its licence."""
    check_clip_id(entry.get("id", ""))
    src = entry.get("source")
    if src not in SOURCES:
        raise EvalStoreError(f"source must be one of {SOURCES}, not {src!r}")
    if src == "customer" and not str(entry.get("permission") or "").strip():
        raise EvalStoreError("customer footage needs the site owner's permission written down (who agreed, and when)")
    if src == "public" and not str(entry.get("licence") or "").strip():
        raise EvalStoreError("public footage needs its licence recorded")
    for key in ("file", "camera", "recorded_at"):
        if not entry.get(key):
            raise EvalStoreError(f"manifest entry is missing {key}")


class EvalStore:
    def __init__(self, root: Optional[os.PathLike] = None, *, check_git: bool = True) -> None:
        self.root = Path(root or os.getenv("CAMTRACK_EVAL_DIR") or DEFAULT_ROOT).resolve()
        if check_git:
            ensure_not_committable(self.root)
        for sub in ("footage", "predictions", "frames", "labels"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    # ---- manifest ----
    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    def manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            return {"version": 1, "clips": []}
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def save_manifest(self, manifest: dict[str, Any]) -> None:
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.manifest_path)

    def clips(self) -> list[dict[str, Any]]:
        return self.manifest()["clips"]

    def clip(self, clip_id: str) -> dict[str, Any]:
        check_clip_id(clip_id)
        for c in self.clips():
            if c["id"] == clip_id:
                return c
        raise EvalStoreError(f"no clip {clip_id!r} in the manifest")

    def add_clip(self, entry: dict[str, Any]) -> dict[str, Any]:
        validate_entry(entry)
        if not (self.root / entry["file"]).exists():
            raise EvalStoreError(f"clip file not found: {entry['file']}")
        m = self.manifest()
        if any(c["id"] == entry["id"] for c in m["clips"]):
            raise EvalStoreError(f"clip {entry['id']!r} is already in the manifest")
        entry = {**entry, "added_at": datetime.now(timezone.utc).isoformat()}
        m["clips"].append(entry)
        self.save_manifest(m)
        return entry

    def update_clip(self, clip_id: str, **fields: Any) -> dict[str, Any]:
        m = self.manifest()
        for c in m["clips"]:
            if c["id"] == check_clip_id(clip_id):
                c.update(fields)
                validate_entry(c)
                self.save_manifest(m)
                return c
        raise EvalStoreError(f"no clip {clip_id!r} in the manifest")

    # ---- per-clip files ----
    def footage_path(self, camera: str, clip_id: str) -> Path:
        cam = re.sub(r"[^A-Za-z0-9_-]+", "_", str(camera))[:40] or "camera"
        return self.root / "footage" / cam / f"{check_clip_id(clip_id)}.mp4"

    def frame_path(self, clip_id: str, index: int) -> Path:
        return self.root / "frames" / check_clip_id(clip_id) / f"{int(index):06d}.jpg"

    def _json(self, sub: str, clip_id: str) -> Path:
        return self.root / sub / f"{check_clip_id(clip_id)}.json"

    def predictions(self, clip_id: str) -> Optional[dict[str, Any]]:
        p = self._json("predictions", clip_id)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def save_predictions(self, clip_id: str, data: dict[str, Any]) -> None:
        self._json("predictions", clip_id).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def labels(self, clip_id: str) -> Optional[dict[str, Any]]:
        p = self._json("labels", clip_id)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def save_labels(self, clip_id: str, data: dict[str, Any]) -> None:
        p = self._json("labels", clip_id)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
