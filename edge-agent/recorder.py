"""Continuous recording on the edge PC, with retention and disk-full eviction (Phase 3).

Footage stays on the site's PC. Each camera is recorded into short WebM (VP8) segments at a low frame
rate and width (defaults: 5 frames a second, 960 px), the same frames the agent already reads. The DVR or
camera keeps its own full-quality copy; this one is for quick review from the dashboard's timeline.

Files are named by camera and UTC time, so the file system is the index (nothing to corrupt in a crash):
    <root>/cam_<id>/<YYYY-MM-DD>/<HHMMSS>-<HHMMSS>.webm      finished segment (start-end)
    <root>/cam_<id>/<YYYY-MM-DD>/<HHMMSS>.part.webm          segment being written
Old segments are deleted after `retention_days`; the oldest go first whenever the recordings pass
`max_gb` or the disk's free space falls below `min_free_gb` (so the event queue and Windows keep room).
"""

from __future__ import annotations

import logging
import os
import queue
import re
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from buffer import fit_width

logger = logging.getLogger("edge-agent")

FINAL_RE = re.compile(r"^(\d{6})-(\d{6})\.webm$")
PART_RE = re.compile(r"^(\d{6})\.part\.webm$")
MERGE_GAP_S = 3.0
# A pause between pictures longer than this ends the segment at the last picture. Before, the open segment was
# closed by the next picture, so a camera outage, or the PC asleep for half an hour, was listed as recorded.
GAP_SPLIT_S = MERGE_GAP_S


@dataclass(frozen=True)
class Segment:
    camera_id: int
    start: datetime  # naive UTC
    end: datetime
    path: Path
    size: int


def _utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)


class RecordingStore:
    def __init__(self, root: str | Path, retention_days: float = 7.0, max_gb: float = 50.0, min_free_gb: float = 5.0,
                 disk_usage: Callable[[str], Any] = shutil.disk_usage) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.retention = timedelta(days=max(0.01, float(retention_days)))
        self.max_bytes = int(float(max_gb) * 1024 ** 3)
        self.min_free = int(float(min_free_gb) * 1024 ** 3)
        self._disk_usage = disk_usage
        self._lock = threading.Lock()
        self.evicted_total = 0

    # -- naming --------------------------------------------------------------------------------
    def part_path(self, camera_id: int, start: datetime) -> Path:
        folder = self.root / f"cam_{int(camera_id)}" / start.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{start.strftime('%H%M%S')}.part.webm"

    def finalize(self, part: Path, start: datetime, end: datetime) -> Optional[Path]:
        """Give a finished part its final name; segments crossing midnight end at 23:59:59 of their day."""
        if not part.exists() or part.stat().st_size == 0:
            part.unlink(missing_ok=True)
            return None
        end = min(end, start.replace(hour=23, minute=59, second=59))
        final = part.with_name(f"{start.strftime('%H%M%S')}-{end.strftime('%H%M%S')}.webm")
        os.replace(part, final)
        return final

    def recover_parts(self) -> int:
        """Segments cut off by a crash or power cut keep what was written, ending at the file's last write."""
        n = 0
        for part in self.root.glob("cam_*/*/*.part.webm"):
            m = PART_RE.match(part.name)
            try:
                day = datetime.strptime(part.parent.name, "%Y-%m-%d")
                start = day.replace(hour=int(m.group(1)[:2]), minute=int(m.group(1)[2:4]), second=int(m.group(1)[4:]))
            except (AttributeError, ValueError):
                continue
            end = max(start, _utc(part.stat().st_mtime))
            if self.finalize(part, start, end):
                n += 1
        return n

    # -- listing -------------------------------------------------------------------------------
    def segments(self, camera_id: Optional[int] = None) -> list[Segment]:
        out = []
        pattern = f"cam_{int(camera_id)}/*/*.webm" if camera_id is not None else "cam_*/*/*.webm"
        for path in self.root.glob(pattern):
            m = FINAL_RE.match(path.name)
            if not m:
                continue
            try:
                cam = int(path.parent.parent.name[4:])
                day = datetime.strptime(path.parent.name, "%Y-%m-%d")
                s, e = m.group(1), m.group(2)
                start = day.replace(hour=int(s[:2]), minute=int(s[2:4]), second=int(s[4:]))
                end = day.replace(hour=int(e[:2]), minute=int(e[2:4]), second=int(e[4:]))
                out.append(Segment(cam, start, max(start, end), path, path.stat().st_size))
            except (ValueError, OSError):
                continue
        return sorted(out, key=lambda seg: (seg.start, seg.camera_id))

    def overlapping(self, camera_id: int, start: datetime, end: datetime) -> list[Segment]:
        return [s for s in self.segments(camera_id) if s.end > start and s.start < end]

    def ranges(self, camera_id: int, since: Optional[datetime] = None, limit: int = 500) -> list[list[str]]:
        """Recorded time as merged [start, end] ISO pairs (UTC), newest last; gaps over 3 s split ranges."""
        merged: list[list[datetime]] = []
        for seg in self.segments(camera_id):
            if since and seg.end < since:
                continue
            if merged and (seg.start - merged[-1][1]).total_seconds() <= MERGE_GAP_S:
                merged[-1][1] = max(merged[-1][1], seg.end)
            else:
                merged.append([seg.start, seg.end])
        return [[a.isoformat() + "Z", b.isoformat() + "Z"] for a, b in merged[-limit:]]

    def report(self, camera_ids: list[int], now: Optional[datetime] = None) -> dict[str, Any]:
        """What goes in the heartbeat: per camera, recorded ranges of the last 7 days, oldest and size."""
        when = now or _utc(time.time())
        out: dict[str, Any] = {}
        for cam in camera_ids:
            segs = self.segments(cam)
            out[str(cam)] = {"ranges": self.ranges(cam, since=when - timedelta(days=7)),
                             "oldest": segs[0].start.isoformat() + "Z" if segs else None,
                             "bytes": sum(s.size for s in segs)}
        return out

    # -- space ---------------------------------------------------------------------------------
    def free_bytes(self) -> int:
        return int(self._disk_usage(str(self.root)).free)

    def total_bytes(self) -> int:
        return sum(s.size for s in self.segments())

    def enforce(self, now: Optional[datetime] = None) -> dict[str, int]:
        """Delete expired segments, then the oldest while over max_gb or under min_free_gb."""
        when = now or _utc(time.time())
        deleted = {"expired": 0, "over_quota": 0, "low_disk": 0, "freed_bytes": 0}
        with self._lock:
            segs = self.segments()
            keep = []
            for seg in segs:
                if seg.end < when - self.retention:
                    seg.path.unlink(missing_ok=True)
                    deleted["expired"] += 1
                    deleted["freed_bytes"] += seg.size
                else:
                    keep.append(seg)
            total = sum(s.size for s in keep)
            for seg in keep:  # oldest first, across all cameras
                over = total > self.max_bytes
                low = self.free_bytes() < self.min_free
                if not over and not low:
                    break
                seg.path.unlink(missing_ok=True)
                deleted["over_quota" if over else "low_disk"] += 1
                deleted["freed_bytes"] += seg.size
                total -= seg.size
            for folder in self.root.glob("cam_*/*"):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
        evicted = deleted["expired"] + deleted["over_quota"] + deleted["low_disk"]
        self.evicted_total += evicted
        if evicted:
            logger.info("Recording space: deleted %d old segment(s) (%d expired, %d over quota, %d low disk)",
                        evicted, deleted["expired"], deleted["over_quota"], deleted["low_disk"])
        return deleted

    def has_room(self) -> bool:
        if self.free_bytes() >= self.min_free:
            return True
        self.enforce()
        return self.free_bytes() >= self.min_free


class CameraRecorder:
    """Records one camera in its own thread. feed() never blocks the camera loop."""

    def __init__(self, store: RecordingStore, camera_id: int, fps: float = 5.0, segment_seconds: float = 60.0,
                 max_width: int = 960, clock: Callable[[], float] = time.time,
                 gap_split_s: float = GAP_SPLIT_S) -> None:
        self.store, self.camera_id = store, int(camera_id)
        self.gap_split_s = float(gap_split_s)
        self.fps = max(1.0, float(fps))
        self.segment_seconds = max(5.0, float(segment_seconds))
        self.max_width = int(max_width)
        self.clock = clock
        self.status = "starting"
        self.frames_written = 0
        self.frames_dropped = 0
        self.segments_finished = 0
        self._q: queue.Queue = queue.Queue(maxsize=int(self.fps * 4))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"recorder-{camera_id}", daemon=True)
        self._thread.start()

    def due(self, last_fed: float, now: float) -> bool:
        return now - last_fed >= 1.0 / self.fps

    def feed(self, frame: np.ndarray, wall_ts: Optional[float] = None) -> None:
        try:
            self._q.put_nowait((frame, self.clock() if wall_ts is None else wall_ts))
        except queue.Full:
            self.frames_dropped += 1

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        self._thread.join(timeout=timeout)

    def _run(self) -> None:
        writer = None
        part: Optional[Path] = None
        seg_start = 0.0
        written_in_seg = 0
        size = (0, 0)
        last_ts = 0.0  # wall time of the last picture written
        last_got = time.monotonic()  # when the last picture reached this thread (real time, not the clock)
        frame_s = 1.0 / self.fps

        def close(end_ts: float) -> None:
            nonlocal writer, part
            if writer is not None:
                writer.release()
                if self.store.finalize(part, _utc(seg_start), _utc(end_ts)):
                    self.segments_finished += 1
                writer, part = None, None

        try:
            while not self._stop.is_set() or not self._q.empty():
                try:
                    frame, ts = self._q.get(timeout=0.5)
                except queue.Empty:
                    # The camera went silent: finish the segment at its last picture now, so the footage up to
                    # the outage is ready and the outage is never listed as recorded.
                    if writer is not None and time.monotonic() - last_got > self.gap_split_s:
                        close(last_ts + frame_s)
                    continue
                last_got = time.monotonic()
                if writer is not None and ts - last_ts > self.gap_split_s:
                    close(last_ts + frame_s)
                elif writer is not None and (ts - seg_start >= self.segment_seconds
                                             or _utc(ts).date() != _utc(seg_start).date()):
                    close(ts)
                frame = fit_width(frame, self.max_width)
                if writer is None:
                    if not self.store.has_room():
                        self.status = "disk_full"
                        self.frames_dropped += 1
                        continue
                    seg_start, written_in_seg = ts, 0
                    size = (frame.shape[1], frame.shape[0])
                    part = self.store.part_path(self.camera_id, _utc(ts))
                    writer = cv2.VideoWriter(str(part), cv2.VideoWriter_fourcc(*"VP80"), self.fps, size)
                    if not writer.isOpened():
                        self.status = "cannot_write"
                        writer = None
                        part.unlink(missing_ok=True)
                        continue
                    self.status = "recording"
                if (frame.shape[1], frame.shape[0]) != size:
                    frame = cv2.resize(frame, size)
                # Keep the video's clock on the wall clock: repeat a frame if the camera loop fell behind,
                # skip one if it ran ahead, so a 60 s segment plays for 60 s.
                expected = int((ts - seg_start) * self.fps) + 1
                repeats = min(int(self.fps * 2), max(0, expected - written_in_seg))
                for _ in range(repeats):
                    writer.write(frame)
                written_in_seg += repeats
                self.frames_written += repeats
                last_ts = ts
        except Exception as exc:  # recording must never stop the camera's alerts
            logger.error("Recording for cam %s stopped: %s", self.camera_id, type(exc).__name__)
            self.status = "error"
        finally:
            close(last_ts + frame_s if last_ts else self.clock())
            if self.status == "recording":
                self.status = "stopped"
