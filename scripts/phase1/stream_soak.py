"""Run the edge agent's CameraWorker (real YOLOX-nano detector) against a stream and record
frames read, read failures, reconnects, recovery time, CPU and RAM.

Examples:
  python scripts/phase1/stream_soak.py --url rtsp://user:pass@127.0.0.1:18554/Streaming/Channels/101 --seconds 7200 --out docs/phase1_soak.json
  python scripts/phase1/stream_soak.py --url ... --seconds 180 --restart-container ct-p1-cam --restart-at 60 --out docs/phase1_recovery.json

Dropped frames = (source FPS x seconds the stream was up) - frames read. Source FPS comes from --source-fps.
On Windows the script asks the OS not to sleep while it runs (closing the lid or pressing the power button
still sleeps the PC). Any pause longer than 5 s (standby) is recorded in "suspend_gaps" and makes "valid" false.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "edge-agent"))

import psutil  # noqa: E402

from agent import CameraWorker  # noqa: E402
from detector import OnnxDetector  # noqa: E402
from queue_db import EventRetryQueue  # noqa: E402

from edge_core.crypto import mask_rtsp_url  # noqa: E402


def keep_awake() -> None:
    if sys.platform == "win32":
        import ctypes

        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--seconds", type=float, default=7200)
    ap.add_argument("--source-fps", type=float, default=15.0)
    ap.add_argument("--sample-every", type=float, default=30.0)
    ap.add_argument("--restart-container", default=None)
    ap.add_argument("--restart-at", type=float, default=60.0)
    ap.add_argument("--model", default=str(ROOT / "edge-agent" / "models" / "yolox_nano.onnx"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--source-note", default="MediaMTX relay re-streaming samples/test.mp4 as H.264 with digest auth; not a physical camera")
    args = ap.parse_args()
    keep_awake()

    proc = psutil.Process(os.getpid())
    proc.cpu_percent(None)
    detector = OnnxDetector(model_path=args.model, conf_threshold=0.45)
    queue = EventRetryQueue(str(Path(tempfile.mkdtemp()) / "soak_queue.db"))
    worker = CameraWorker({"id": 1, "rtsp_url": args.url, "zones": []}, detector=detector, queue_db=queue, sample_fps=5.0)
    worker.start()

    started = time.monotonic()
    samples, up_seconds, last_t = [], 0.0, started
    restart_done, restart_t, recovered_t, reconnects_before = False, None, None, 0
    suspend_gaps: list[dict] = []
    next_sample = started + args.sample_every
    while time.monotonic() - started < args.seconds:
        time.sleep(0.25)
        now = time.monotonic()
        if now - last_t > 5.0:  # the loop sleeps 0.25 s; a long gap means the PC was suspended
            suspend_gaps.append({"at_s": round(last_t - started, 1), "seconds": round(now - last_t, 1)})
            print(json.dumps({"suspend_gap": suspend_gaps[-1]}), flush=True)
        elif worker.status == "online":
            up_seconds += now - last_t
        last_t = now
        if args.restart_container and not restart_done and now - started >= args.restart_at:
            reconnects_before = worker.reconnects
            restart_t = time.monotonic()
            subprocess.run(["docker", "restart", args.restart_container], check=True, capture_output=True)
            restart_done = True
        if restart_done and recovered_t is None and worker.reconnects > reconnects_before and worker.status == "online":
            recovered_t = time.monotonic()
        if now >= next_sample:
            next_sample = max(next_sample + args.sample_every, now)  # no burst of catch-up samples after a pause
            samples.append({
                "t": round(now - started, 1), "status": worker.status, "frames_read": worker.frames_read,
                "read_failures": worker.read_failures, "reconnects": worker.reconnects, "stalls": worker.stalls,
                "stream_fps": worker.stream_fps,
                "processed_fps": worker.measured_fps, "health": worker.health_report.get("state"),
                "cpu_pct": round(proc.cpu_percent(None), 1), "rss_mb": round(proc.memory_info().rss / 1e6, 1),
            })
            print(json.dumps(samples[-1]), flush=True)
    worker.stop()
    elapsed = time.monotonic() - started
    expected = args.source_fps * up_seconds
    cpu = [s["cpu_pct"] for s in samples[1:]] or [0]
    rss = [s["rss_mb"] for s in samples] or [0]
    report = {
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": mask_rtsp_url(args.url),
        "source_note": args.source_note,
        "valid": not suspend_gaps,
        "suspend_gaps": suspend_gaps,
        "seconds": round(elapsed, 1),
        "seconds_stream_up": round(up_seconds, 1),
        "source_fps": args.source_fps,
        "frames_expected": int(expected),
        "frames_read": worker.frames_read,
        "frames_dropped": max(0, int(expected) - worker.frames_read),
        "dropped_pct": round(100 * max(0.0, expected - worker.frames_read) / expected, 3) if expected else None,
        "read_failures": worker.read_failures,
        "reconnects": worker.reconnects,
        "stalls": worker.stalls,
        "cpu_pct_mean": round(sum(cpu) / len(cpu), 1),
        "cpu_pct_max": max(cpu),
        "cpu_note": "percent of one core, whole process (decode + YOLOX-nano at 5 FPS)",
        "rss_mb_start": rss[0],
        "rss_mb_end": rss[-1],
        "rss_mb_max": max(rss),
        "machine": {"cpu_count": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1)},
        "samples": samples,
    }
    if args.restart_container:
        report["restart"] = {"container": args.restart_container, "at_s": args.restart_at,
                             "recovery_seconds": round(recovered_t - restart_t, 1) if recovered_t else None}
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "samples"}, indent=2))


if __name__ == "__main__":
    main()
