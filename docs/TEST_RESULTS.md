# CamTrack Measured Test & Real-Video Evaluation Results

- **Generated:** 2026-12-05T17:10:01.965111+00:00
- **Footage:** `samples/test.mp4` (25 frames @ 640x360)
- **Rule:** Every number below was measured directly on this machine (3 repeated runs per model).

## 1. Real-Video Inference & Capacity Measurements

| Model | Providers | Latency (ms/frame) | Throughput (FPS) | Streams @ 5 FPS | Hard-Case Health Signals |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `yolox_nano.onnx` | CPUExecutionProvider | 43.18 ± 3.49 | 23.27 ± 1.96 | **4** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |
| `yolox_s.onnx` | CPUExecutionProvider | 155.41 ± 5.86 | 6.44 ± 0.25 | **1** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |

## 2. Promotion Gate Decision (Step 6)
- **Core Platform, Auth/RBAC, Registry, Alembic Migrations, NVR Ring Buffer, Metadata Search:** Verified by automated tests.
- **YOLOX COCO-80 (`yolox_nano`, `yolox_s`) + Core 7 Analyzers:** Kept at `EXPERIMENTAL` / `BETA` until multi-hour RTSP MediaMTX soak test and ground-truth precision/recall >= 85% across labeled customer clips are completed.
- **Vertical-Specific Classifiers, RNG Worker Efficiency, Static ROI:** Remain `DISABLED` (no labeled held-out vertical dataset >= 70% yet).
