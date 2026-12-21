# CamTrack detector speed and capacity (sample clip)

- **Generated:** 2026-12-21T08:47:16.446731+00:00
- **Footage:** `samples/test.mp4` (25 frames @ 640x360)
- **Rule:** Every number below was measured directly on this machine (3 repeated runs per model).

## 1. Real-Video Inference & Capacity Measurements

| Model | Providers | Latency (ms/frame) | Throughput (FPS) | Streams @ 5 FPS | Hard-Case Health Signals |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `yolox_nano.onnx` | CPUExecutionProvider | 13.6 ± 0.88 | 73.73 ± 4.85 | **14** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |
| `yolox_s.onnx` | CPUExecutionProvider | 138.78 ± 17.41 | 7.28 ± 0.94 | **1** | baseline: ok, night_low_luma: {'camera_dark_blocked': 5}, low_res: {'camera_blurred': 5}, glare: ok, camera_shake: ok |

## 2. What this does and does not show
- Measures detector **speed and capacity** on this machine only, using the bundled sample clip.
- It does **not** measure accuracy: the sample has no ground-truth labels, so no precision/recall is claimed.
- Accuracy gates (precision >= 70% BETA, >= 85% REAL) need labelled real customer footage (build plan Phase 2).
