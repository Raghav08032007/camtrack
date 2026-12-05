# Architecture & Implementation Decisions

## 1. Detector Interface & Licensing (No Ultralytics/YOLO)
- **Interface**: `detect(frame) -> list[{"label": str, "confidence": float, "bbox": [x1, y1, x2, y2]}]` in `edge-agent/detector.py`.
- **Default for Dev/Testing**: `MockDetector` uses foreground contour blobs (from OpenCV motion masks or high-contrast regions) labeled as `person` so the full pipeline (motion filter -> tracker -> zone intrusion -> clip recording -> upload -> Telegram alert) runs end-to-end with zero external weight downloads.
- **Production Adapter**: `OnnxDetector` loads a permissively licensed ONNX model (e.g., **YOLOX** Apache-2.0 or **RF-DETR** N/S/M/L Apache-2.0) via `onnxruntime`. Ultralytics AGPL-3.0 code is strictly excluded.

## 2. Multi-Tenancy & Security
- Every domain table (`users`, `sites`, `cameras`, `zones`, `events`, `alert_channels`, `edge_agents`, `audit_logs`) is scoped by `organization_id`.
- All user-facing API routes extract `organization_id` from the verified JWT (`get_jwt()["org_id"]`) and filter every query by `organization_id`, returning `404` on cross-tenant IDs.
- RTSP URLs and Telegram bot tokens are encrypted at rest with **Fernet** (`FERNET_KEY` from `.env`) and masked (`****`) in all API responses and logs.

## 3. Storage Interface
- `backend/app/storage.py` defines an abstract `StorageBackend` (`save_bytes`, `read_bytes`, `delete`) with `LocalStorageBackend` storing snapshots and 15s MP4 clips under `STORAGE_DIR` (default `./storage`). An S3/R2 backend can be swapped in without changing routes.

## 4. Camera Offline Threshold (90s)
- Edge agents send `POST /api/edge/heartbeat` every **30 seconds** with per-camera FPS and error counts.
- An APScheduler background job checks every **30 seconds** and marks any camera `offline` if `last_seen_at` is older than **90 seconds** (or if no heartbeat arrived within 90s).

## 5. Clip Encoding & Browser Playback
- `edge-agent/buffer.py` maintains a rolling deque of frames (`5s` pre-event + `10s` post-event at ~5 fps). Clips are written with OpenCV/FFmpeg (`avc1`/`mp4v`) and served over `GET /api/storage/<path>` with HTTP Range support for browser `<video>` playback.

## 6. Truth Audit & Feature Registry (Step 0)
- `features.yaml` is the single source of truth for feature readiness (`REAL | BETA | EXPERIMENTAL | DISABLED | NOT_FEASIBLE`).
- Features returning simulated/RNG outputs in production (`vertical_ai_simulated_training`, `worker_efficiency_simulated`, `pain_points_static_catalog`, `owner_watch_simulated_job`) and unconfigured payment/messaging stubs (`billing_razorpay_whatsapp_live`) are marked `DISABLED` and hidden from production navigation until backed by real data/video and passing Step 6 promotion gates.
- Policy exclusions (`NOT_FEASIBLE`): face recognition, per-employee scoring, emotion/suspicion scoring, weapon detection, and cross-camera re-identification are excluded.

## 7. Measured Edge Capacity & Analyzer Pipeline (Step 2)
- Measured on this machine (`CPUExecutionProvider`, 10 decoded frames from `samples/test.mp4`):
  - `yolox_nano.onnx`: **43.93 ms/frame** (`22.76 FPS`), **4 streams** at 5 FPS target per stream.
  - `yolox_s.onnx`: **155.07 ms/frame** (`6.45 FPS`), **1 stream** at 5 FPS target per stream.
- `AnalyzerPipeline` runs 7 core analyzers (`zone_intrusion`, `in_out_counting`, `queue_wait`, `counter_staffed`, `dwell_loitering`, `camera_health`, `vehicle_gate`) and keeps `fire_smoke`, `fall_assistive`, `spill`, and `ppe` opt-in experimental.
- `edge_core/pos_matching.py` correlates POS CSV/webhook timestamps with counter staffing for **human review only** (no automated accusation).
