"""Continuous NVR Ring Recorder with Retention Limits & Disk-Full Eviction (Step 4 P1)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class ContinuousRingRecorder:
    """Manages per-camera continuous MP4 segments with strict retention and disk quota eviction."""

    def __init__(
        self,
        base_dir: str | Path = "./storage/nvr_ring",
        max_disk_mb: float = 500.0,
        retention_hours: float = 24.0,
    ) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.max_disk_bytes = int(max_disk_mb * 1024 * 1024)
        self.retention_hours = retention_hours
        self.index_path = self.base_dir / "segments.json"

    def _load_index(self) -> list[dict[str, Any]]:
        if not self.index_path.exists():
            return []
        try:
            return json.loads(self.index_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_index(self, items: list[dict[str, Any]]) -> None:
        self.index_path.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def write_segment(
        self,
        camera_id: int,
        segment_bytes: bytes,
        start_ts: datetime | None = None,
        duration_sec: float = 60.0,
    ) -> dict[str, Any]:
        ts = start_ts or datetime.now(timezone.utc)
        cam_dir = self.base_dir / f"cam_{camera_id}"
        cam_dir.mkdir(parents=True, exist_ok=True)
        fname = f"seg_{ts.strftime('%Y%m%dT%H%M%S')}_{len(segment_bytes)}.mp4"
        fpath = cam_dir / fname
        fpath.write_bytes(segment_bytes)

        items = self._load_index()
        entry = {
            "camera_id": camera_id,
            "path": str(fpath),
            "size_bytes": len(segment_bytes),
            "start_ts": ts.isoformat(),
            "duration_sec": duration_sec,
        }
        items.append(entry)
        self._save_index(items)
        self.enforce_limits(now=ts)
        return entry

    def enforce_limits(self, now: datetime | None = None) -> dict[str, int]:
        """Evict expired segments and oldest segments if total disk exceeds max_disk_bytes."""
        ref_now = now or datetime.now(timezone.utc)
        cutoff = ref_now - timedelta(hours=self.retention_hours)
        items = self._load_index()

        kept: list[dict[str, Any]] = []
        evicted_retention = 0
        for it in items:
            try:
                st = datetime.fromisoformat(it["start_ts"])
                if st.tzinfo is None:
                    st = st.replace(tzinfo=timezone.utc)
            except Exception:
                st = ref_now
            if st < cutoff:
                p = Path(it["path"])
                if p.exists():
                    p.unlink(missing_ok=True)
                evicted_retention += 1
            else:
                kept.append(it)

        total_bytes = sum(int(i.get("size_bytes", 0)) for i in kept)
        evicted_disk = 0
        while total_bytes > self.max_disk_bytes and kept:
            oldest = kept.pop(0)
            p = Path(oldest["path"])
            if p.exists():
                p.unlink(missing_ok=True)
            total_bytes -= int(oldest.get("size_bytes", 0))
            evicted_disk += 1

        self._save_index(kept)
        return {"evicted_retention": evicted_retention, "evicted_disk": evicted_disk, "remaining": len(kept)}

    def list_segments(self, camera_id: int | None = None) -> list[dict[str, Any]]:
        items = self._load_index()
        if camera_id is not None:
            items = [i for i in items if int(i["camera_id"]) == int(camera_id)]
        return items
