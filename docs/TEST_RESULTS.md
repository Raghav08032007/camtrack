# CamTrack Measured Test & Real-Video Evaluation Results

- **Generated:** 2026-12-20T14:20:55.455097+00:00
- **Footage:** `samples/test.mp4` (25 frames @ 640x360)
- **Rule:** Every number below was measured directly on this machine (3 repeated runs per model).

## 1. Real-Video Inference & Capacity Measurements

| Model | Providers | Latency (ms/frame) | Throughput (FPS) | Streams @ 5 FPS | Hard-Case Health Signals |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `yolox_nano.onnx` | CPUExecutionProvider | 13.55 ± 1.45 | 74.4 ± 8.11 | **14** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |
| `yolox_s.onnx` | CPUExecutionProvider | 91.86 ± 1.95 | 10.89 ± 0.23 | **2** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |

## 2. Promotion Gate Decision (Step 6)
- **Core Platform, Auth/RBAC, Registry, Alembic Migrations, NVR Ring Buffer, Metadata Search:** Verified by automated tests.
- **YOLOX COCO-80 (`yolox_nano`, `yolox_s`) + Core 7 Analyzers:** Kept at `EXPERIMENTAL` / `BETA` until multi-hour RTSP MediaMTX soak test and ground-truth precision/recall >= 85% across labeled customer clips are completed.
- **Vertical-Specific Classifiers, RNG Worker Efficiency, Static ROI:** Remain `DISABLED` (no labeled held-out vertical dataset >= 70% yet).
