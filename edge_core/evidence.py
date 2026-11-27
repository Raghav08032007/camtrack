"""Tamper-proof SHA-256 evidence packs and 60-second highlights reel generation (no Flask imports)."""

import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import os
import tempfile
from typing import Any, Optional
import zipfile

import cv2
import numpy as np


def build_evidence_pack_zip(
    event_dict: dict[str, Any],
    snapshot_bytes: Optional[bytes] = None,
    clip_bytes: Optional[bytes] = None,
    exported_by: str = "owner",
) -> tuple[bytes, str]:
    """Create a ZIP containing event.json, snapshot.jpg, optional clip.mp4, and manifest.sha256."""
    exported_at = datetime.now(timezone.utc).isoformat()
    clean_meta = {k: v for k, v in event_dict.items() if k != "snapshot_b64"}
    clean_meta["exported_at"] = exported_at
    clean_meta["exported_by"] = exported_by

    event_json_bytes = json.dumps(clean_meta, indent=2).encode("utf-8")

    if snapshot_bytes is None:
        snap_b64 = event_dict.get("snapshot_b64") or ""
        if snap_b64:
            snapshot_bytes = base64.b64decode(snap_b64)
        else:
            blank = np.zeros((240, 320, 3), dtype=np.uint8)
            cv2.putText(blank, "No snapshot", (70, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            _, buf = cv2.imencode(".jpg", blank)
            snapshot_bytes = buf.tobytes()

    hashes = {
        "event.json": hashlib.sha256(event_json_bytes).hexdigest(),
        "snapshot.jpg": hashlib.sha256(snapshot_bytes).hexdigest(),
    }
    if clip_bytes:
        hashes["clip.mp4"] = hashlib.sha256(clip_bytes).hexdigest()

    manifest_lines = [f"{digest}  {fname}" for fname, digest in hashes.items()]
    manifest_bytes = ("\n".join(manifest_lines) + "\n").encode("utf-8")
    manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()

    custody_txt = (
        f"CamTrack Chain-of-Custody Record\n"
        f"Event ID: {event_dict.get('id')}\n"
        f"Organization ID: {event_dict.get('organization_id')}\n"
        f"Camera: {event_dict.get('camera_name') or event_dict.get('camera_id')}\n"
        f"Exported At (UTC): {exported_at}\n"
        f"Exported By: {exported_by}\n"
        f"Manifest SHA-256: {manifest_digest}\n"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("event.json", event_json_bytes)
        zf.writestr("snapshot.jpg", snapshot_bytes)
        if clip_bytes:
            zf.writestr("clip.mp4", clip_bytes)
        zf.writestr("manifest.sha256", manifest_bytes)
        zf.writestr("chain_of_custody.txt", custody_txt)

    return buf.getvalue(), manifest_digest


def build_highlights_reel_mp4(
    items: list[tuple[dict[str, Any], Optional[bytes]]],
    fps: int = 2,
    seconds_per_event: int = 2,
) -> bytes:
    """Stitch (event_dict, snapshot_bytes) pairs into a compact MP4 highlights reel."""
    width, height = 640, 360
    fd, tmp_path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)

    try:
        writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*"mp4v"), float(fps), (width, height))
        selected = items[:15]

        if not selected:
            card = np.full((height, width, 3), 28, dtype=np.uint8)
            cv2.putText(card, "CamTrack Daily Highlights", (130, 160), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            cv2.putText(card, "No events recorded in the last 24h", (135, 205), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (160, 220, 200), 1)
            for _ in range(fps * 2):
                writer.write(card)
        else:
            for evt, snap_bytes in selected:
                if snap_bytes:
                    arr = np.frombuffer(snap_bytes, dtype=np.uint8)
                    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    frame = cv2.resize(frame, (width, height)) if frame is not None else np.full((height, width, 3), 30, dtype=np.uint8)
                else:
                    frame = np.full((height, width, 3), 30, dtype=np.uint8)

                cv2.rectangle(frame, (0, height - 56), (width, height), (15, 23, 42), -1)
                title = f"[{str(evt.get('severity', 'low')).upper()}] {evt.get('type', 'event')}".upper()[:60]
                ts = str(evt.get("occurred_at") or "")[:19].replace("T", " ")
                cv2.putText(frame, title, (12, height - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
                cv2.putText(frame, f"Cam: {evt.get('camera_name') or evt.get('camera_id')} | {ts}", (12, height - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (165, 180, 252), 1)

                for _ in range(fps * seconds_per_event):
                    writer.write(frame)

        writer.release()
        with open(tmp_path, "rb") as fh:
            return fh.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
