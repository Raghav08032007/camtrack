"""Record short evaluation clips from the shop's own cameras, onto this PC only.

Customer footage needs the site owner's permission, written down with --permission ("who agreed, and when").
Camera addresses come from the CamTrack server with the edge agent's own key (edge-agent/config.yaml), exactly as
the agent gets them; passwords are never printed. Nothing is uploaded anywhere.

    python scripts/phase2/record_clips.py --permission "Owner R. agreed 2026-12-26; footage stays on this PC" \
        --camera "Door" --seconds 120 --clips 6 --every-minutes 60
    python scripts/phase2/record_clips.py --source rtsp://127.0.0.1:8554/test --source-kind test_relay --seconds 30
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from edge_core.crypto import mask_rtsp_url  # noqa: E402
from scripts.phase2.evalstore import EvalStore, EvalStoreError  # noqa: E402


def light_tag(mean_brightness: float, local_hour: int) -> dict[str, Any]:
    """Recording conditions, for splitting results by day and night. A tag only: the labeller can correct it."""
    return {"local_hour": local_hour, "mean_brightness": round(mean_brightness, 1),
            "light": "day" if 6 <= local_hour < 18 else "night"}


def record_clip(url: str, out_path: Path, seconds: float, *, open_timeout: float = 15.0) -> dict[str, Any]:
    """Copy `seconds` of video to an MP4 file. Returns the measured fps, size and mean brightness."""
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG) if "://" in url else cv2.VideoCapture(url)
    deadline = time.monotonic() + open_timeout
    ok, frame = cap.read()
    while not ok and time.monotonic() < deadline:
        time.sleep(0.5)
        ok, frame = cap.read()
    if not ok or frame is None:
        cap.release()
        raise RuntimeError("could not read a frame from the camera")
    h, w = frame.shape[:2]
    nominal = cap.get(cv2.CAP_PROP_FPS) or 0.0
    fps_for_file = nominal if 1.0 <= nominal <= 60.0 else 15.0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps_for_file, (w, h))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("could not open the MP4 writer")
    frames, brightness, live = 0, [], "://" in url
    started = time.monotonic()
    try:
        while ok and frame is not None and time.monotonic() - started < seconds:
            if frame.shape[:2] != (h, w):
                frame = cv2.resize(frame, (w, h))
            writer.write(frame)
            frames += 1
            if frames % 10 == 1:
                brightness.append(float(np.mean(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))))
            ok, frame = cap.read()
            if not live and frames >= seconds * fps_for_file:
                break
    finally:
        writer.release()
        cap.release()
    elapsed = time.monotonic() - started
    measured = frames / elapsed if live and elapsed > 0 else fps_for_file
    if live and abs(measured - fps_for_file) > 0.5:
        # the file was written at the camera's nominal rate; rewrite the rate so playback time matches real time
        _retime(out_path, measured, (w, h))
    return {"frames": frames, "duration_s": round(frames / (measured or fps_for_file), 2),
            "fps": round(measured or fps_for_file, 2), "width": w, "height": h,
            "mean_brightness": float(np.mean(brightness)) if brightness else 0.0}


def _retime(path: Path, fps: float, size: tuple[int, int]) -> None:
    tmp = path.with_suffix(".retime.mp4")
    cap = cv2.VideoCapture(str(path))
    writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), max(1.0, fps), size)
    ok, frame = cap.read()
    while ok:
        writer.write(frame)
        ok, frame = cap.read()
    writer.release()
    cap.release()
    tmp.replace(path)


def server_cameras(config_path: Path) -> list[dict[str, Any]]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    backend, key = str(cfg.get("backend_url") or "").rstrip("/"), cfg.get("api_key")
    if not backend or not key:
        raise SystemExit(f"{config_path} has no backend_url/api_key; pair the agent first (camtrack-agent --pair CODE)")
    res = requests.get(f"{backend}/api/edge/config", headers={"X-API-Key": key}, timeout=15)
    if res.status_code != 200:
        raise SystemExit(f"the server refused the agent key (HTTP {res.status_code})")
    return res.json().get("cameras") or []


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="edge-agent/config.yaml", help="edge agent config with backend_url and api_key")
    ap.add_argument("--camera", action="append", help="camera name or id (repeat; default: every camera)")
    ap.add_argument("--source", help="record from this URL or file instead of the server's cameras")
    ap.add_argument("--source-kind", choices=("customer", "public", "test_relay"), default=None)
    ap.add_argument("--camera-name", help="label for --source recordings")
    ap.add_argument("--permission", default="", help="customer footage: who agreed to the recording, and when")
    ap.add_argument("--licence", default="", help="public footage: its licence")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--clips", type=int, default=1, help="clips per camera")
    ap.add_argument("--every-minutes", type=float, default=0.0, help="wait between rounds (spread over day and night)")
    ap.add_argument("--eval-dir", default=None)
    args = ap.parse_args(argv)

    kind = args.source_kind or ("test_relay" if args.source else "customer")
    if kind == "customer" and not args.permission.strip():
        print("Refusing to record: customer footage needs --permission (who agreed, and when).", file=sys.stderr)
        return 2
    if kind == "public" and not args.licence.strip():
        print("Refusing: public footage needs --licence.", file=sys.stderr)
        return 2
    try:
        store = EvalStore(args.eval_dir)
    except EvalStoreError as exc:
        print(f"Refusing: {exc}", file=sys.stderr)
        return 2

    if args.source:
        targets = [{"id": None, "name": args.camera_name or "source", "rtsp_url": args.source, "zones": []}]
    else:
        cams = server_cameras(Path(args.config))
        wanted = {str(c) for c in (args.camera or [])}
        targets = [c for c in cams if not wanted or str(c["id"]) in wanted or c["name"] in wanted]
        if not targets:
            print("No matching cameras on the server.", file=sys.stderr)
            return 2

    for rnd in range(args.clips):
        if rnd and args.every_minutes > 0:
            time.sleep(args.every_minutes * 60)
        for cam in targets:
            now = datetime.now(timezone.utc)
            local = now.astimezone()
            clip_id = f"{(cam['id'] or cam['name'])}_{local.strftime('%Y%m%d_%H%M%S')}"
            clip_id = "".join(ch if ch.isalnum() or ch in "_-." else "_" for ch in str(clip_id))
            out = store.footage_path(cam["name"], clip_id)
            print(f"Recording {args.seconds:.0f} s from {cam['name']} ({mask_rtsp_url(cam['rtsp_url'])}) ...", flush=True)
            try:
                info = record_clip(cam["rtsp_url"], out, args.seconds)
            except RuntimeError as exc:
                print(f"  failed: {exc}", file=sys.stderr)
                continue
            entry = {
                "id": clip_id, "file": out.relative_to(store.root).as_posix(), "camera": cam["name"],
                "camera_id": cam["id"], "recorded_at": now.isoformat(), "source": kind,
                "permission": args.permission.strip() or None, "licence": args.licence.strip() or None,
                "duration_s": info["duration_s"], "fps": info["fps"], "width": info["width"], "height": info["height"],
                "conditions": light_tag(info["mean_brightness"], local.hour),
                "zones": cam.get("zones") or [], "analyzer_config": cam.get("analyzer_config"),
                "experimental_analyzers": cam.get("experimental_analyzers"),
            }
            store.add_clip(entry)
            print(f"  saved {entry['file']}: {info['frames']} frames, {info['fps']} fps, {info['width']}x{info['height']}, "
                  f"{entry['conditions']['light']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
