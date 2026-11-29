"""Mapped Open-Source GitHub Repositories -> CamTrack Features & Local VLM (Colibri) Config."""

from __future__ import annotations

from typing import Any

GITHUB_REPO_MAP: list[dict[str, Any]] = [
    {
        "repo": "Megvii-BaseDetection/YOLOX",
        "license": "Apache-2.0",
        "category": "Object Detection",
        "status": "active",
        "how_it_works": "Anchor-free YOLO exported to yolox_nano.onnx running via onnxruntime on CPU/GPU.",
        "mapped_features": [
            "Person, vehicle, cattle & object detection across all 5 business cockpits",
            "Retail queue & footfall counting",
            "Farming wild-animal & tractor detection",
        ],
        "camtrack_module": "edge-agent/detector.py (OnnxDetector)",
    },
    {
        "repo": "FoundationVision/ByteTrack",
        "license": "MIT",
        "category": "Motion & Multi-Object Tracking",
        "status": "active",
        "how_it_works": "Kalman-like IoU association of high & low confidence boxes to keep stable track IDs.",
        "mapped_features": [
            "Visitor path tracking & dwell time",
            "Line-crossing direction (entry/exit)",
            "Queue wait-time & rider handover SLA",
        ],
        "camtrack_module": "edge_core/bytetrack.py",
    },
    {
        "repo": "tryolabs/norfair",
        "license": "BSD-3-Clause",
        "category": "2D Keypoint & Motion Tracking",
        "status": "mapped",
        "how_it_works": "Lightweight Python distance-based tracker for custom bounding boxes & pose keypoints.",
        "mapped_features": [
            "Fall & immobility tracking (lone worker, clinic, downer cow)",
            "Custom zone dwell timers",
        ],
        "camtrack_module": "edge_core/fall_detection.py",
    },
    {
        "repo": "roboflow/supervision",
        "license": "MIT",
        "category": "Zone, Line & Heatmap Toolkit",
        "status": "mapped",
        "how_it_works": "Model-agnostic polygon zones, line counters, and heatmap annotators.",
        "mapped_features": [
            "Retail & factory zone heatmaps",
            "Perimeter polygon intrusion & tripwire crossing",
        ],
        "camtrack_module": "edge-agent/zones.py & edge_core/heatmap.py",
    },
    {
        "repo": "open-mmlab/mmaction2",
        "license": "Apache-2.0",
        "category": "Video Action Recognition",
        "status": "roadmap_gpu",
        "how_it_works": "Temporal video action classifier (falling, fighting, shoplifting concealment, PPE actions).",
        "mapped_features": [
            "Retail concealment & tag-swap action verification",
            "Factory heavy-lift posture & fall action confirmation",
        ],
        "camtrack_module": "edge_core/retail_vision.py & edge_core/safety.py",
    },
    {
        "repo": "bluenviron/mediamtx",
        "license": "MIT",
        "category": "RTSP / WebRTC / HLS Router",
        "status": "configured",
        "how_it_works": "Zero-dependency Go server bridging RTSP cameras to HLS & sub-second WebRTC.",
        "mapped_features": [
            "Multi-camera HLS playback (HlsPlayer.jsx)",
            "Sub-second WebRTC live view when Docker is enabled",
        ],
        "camtrack_module": "mediamtx.yml",
    },
    {
        "repo": "blakeblackshear/frigate",
        "license": "MIT",
        "category": "Local AI NVR Architecture",
        "status": "reference_active",
        "how_it_works": "Local RTSP decode + motion pre-filter + event-only clip recording.",
        "mapped_features": [
            "MOG2 motion pre-filter before ONNX inference",
            "Rolling 15-second evidence clip buffer",
        ],
        "camtrack_module": "edge-agent/agent.py & edge-agent/buffer.py",
    },
    {
        "repo": "koush/scrypted",
        "license": "MIT/Apache",
        "category": "Low-Latency Stream Bridge",
        "status": "reference",
        "how_it_works": "Fast RTSP/ONVIF stream relay for instant browser & mobile playback.",
        "mapped_features": [
            "Direct Live MJPEG browser streaming without Docker (/api/cameras/<id>/mjpeg)",
            "ONVIF LAN camera auto-discovery",
        ],
        "camtrack_module": "backend/app/routes.py & edge_core/onvif_discovery.py",
    },
    {
        "repo": "kerberos-io/agent",
        "license": "MIT",
        "category": "Containerized Edge Agent",
        "status": "reference",
        "how_it_works": "Lightweight edge agent capturing motion clips and syncing to a central CRM.",
        "mapped_features": [
            "Offline SQLite retry queue (edge_queue.db)",
            "30s heartbeat & remote /api/edge/config sync",
        ],
        "camtrack_module": "edge-agent/queue_db.py",
    },
    {
        "repo": "zoneminder/zoneminder",
        "license": "GPL-2.0",
        "category": "Traditional Multi-Cam NVR",
        "status": "reference_only",
        "how_it_works": "Zone masking, PTZ & multi-channel NVR management (kept separate due to GPL-2.0).",
        "mapped_features": ["1-Click NVR Multi-Channel Importer & zone masking concepts"],
        "camtrack_module": "backend/app/routes.py (/api/cameras/nvr-import)",
    },
    {
        "repo": "JustVugg/colibri",
        "license": "Open Source (C)",
        "category": "Local VLM / MoE LLM Inference",
        "status": "integrated",
        "how_it_works": "Runs quantized VLMs/LLMs via NVMe+RAM+GPU (coli serve OpenAI-compatible API).",
        "mapped_features": [
            "Secondary snapshot verification (PPE, fire, false-alarm filter)",
            "Offline EN / TA / HI Owner Copilot & morning summaries",
        ],
        "camtrack_module": "edge_core/colibri_client.py (/api/vision/colibri-verify)",
    },
    {
        "repo": "roryclear/clearcam",
        "license": "GPL-3.0 (Clean-Room Bridge)",
        "category": "AI NVR & E2EE Surveillance",
        "status": "integrated",
        "how_it_works": "Local AI NVR with visual search, VLM alerts, VAPID web push & E2EE clips.",
        "mapped_features": [
            "ClearCam/Frigate/Viseron edge bridge (/api/edge/clearcam-ingest)",
            "Fernet E2EE clip vault & Sonata-style visual search",
            "VLM alert summaries & VAPID Web Push",
        ],
        "camtrack_module": "backend/app/clearcam_routes.py & ClearCamHubPage.jsx",
    },
    {
        "repo": "robert-lindskog/viseron",
        "license": "MIT",
        "category": "Modular AI NVR",
        "status": "integrated",
        "how_it_works": "Modular NVR pipeline combining motion, object, face & ALPR detectors.",
        "mapped_features": [
            "Multi-detector pipeline health & status (/api/clearcam/pipeline-status)",
            "Staff uniform exclusion & ALPR watchlist",
        ],
        "camtrack_module": "edge_core/clearcam_nvr.py & vertical_routes.py",
    },
    {
        "repo": "scottlamb/moonfire-nvr",
        "license": "Apache-2.0",
        "category": "24x7 NVR Recording & Retention",
        "status": "integrated",
        "how_it_works": "High-efficiency 24x7 RTSP timeline bucketing and storage retention pruning.",
        "mapped_features": [
            "24-hour NVR timeline scrubber (/api/clearcam/nvr-timeline)",
            "Storage retention policy & auto-pruning (/api/clearcam/retention-policy)",
        ],
        "camtrack_module": "edge_core/clearcam_nvr.py",
    },
    {
        "repo": "ispysoftware/agent-dv-open",
        "license": "Open Source",
        "category": "Enterprise DVR / PTZ / Floorplan",
        "status": "integrated",
        "how_it_works": "Multi-camera NVR with interactive floorplans and PTZ preset control.",
        "mapped_features": [
            "2D interactive floorplan & cross-camera path (/api/clearcam/floorplan)",
            "PTZ pan/tilt/zoom & preset controller (/api/clearcam/ptz-control)",
        ],
        "camtrack_module": "edge_core/clearcam_nvr.py & ClearCamHubPage.jsx",
    },
    {
        "repo": "PaddlePaddle/PaddleOCR",
        "license": "Apache-2.0",
        "category": "ALPR & Receipt/Weighbridge OCR",
        "status": "integrated",
        "how_it_works": "Extracts license plates, truck numbers, weighbridge displays & POS bill totals from frames.",
        "mapped_features": [
            "Truck & vehicle ALPR gate logs",
            "Weighbridge & POS bill OCR cross-check",
        ],
        "camtrack_module": "edge_core/pta_analyzer.py & ocr_alpr.py",
    },
    {
        "repo": "google-ai-edge/mediapipe",
        "license": "Apache-2.0",
        "category": "Pose & Hand Keypoint Action AI",
        "status": "integrated",
        "how_it_works": "CPU-friendly skeletal pose & hand-landmark tracking for human actions.",
        "mapped_features": [
            "Worker lifting posture & fall detection",
            "Cash-drawer hand reach & kitchen glove/wash gestures",
        ],
        "camtrack_module": "edge_core/pta_analyzer.py",
    },
    {
        "repo": "openvinotoolkit/anomalib",
        "license": "Apache-2.0",
        "category": "Unsupervised Surface & Spill Anomaly",
        "status": "integrated",
        "how_it_works": "Detects floor spills, packaging defects & visual anomalies without labeled defect sets.",
        "mapped_features": [
            "Chemical/oil floor spill detection",
            "Packaging & shelf-gap visual anomaly",
        ],
        "camtrack_module": "edge_core/pta_analyzer.py",
    },
    {
        "repo": "NVIDIA-AI-IOT/deepstream_python_apps",
        "license": "Apache-2.0",
        "category": "Multi-Stream GPU Scaling",
        "status": "roadmap_gpu",
        "how_it_works": "TensorRT GStreamer pipeline for 16-64 simultaneous 1080p/4K RTSP streams.",
        "mapped_features": ["Enterprise multi-stream GPU scaling"],
        "camtrack_module": "edge-agent/detector.py (CUDAExecutionProvider)",
    },
    {
        "repo": "xenova/transformers.js",
        "license": "Apache-2.0",
        "category": "In-Browser Zero-Backend AI",
        "status": "mapped",
        "how_it_works": "Runs quantized WebGPU/WASM vision models directly inside the browser tab.",
        "mapped_features": ["Zero-backend browser demo mode"],
        "camtrack_module": "frontend/src/pages/VisionToolsPage.jsx",
    },
    {
        "repo": "deepinsight/insightface",
        "license": "MIT",
        "category": "Opt-In Staff & VIP Re-ID",
        "status": "mapped",
        "how_it_works": "Face embedding matching (opt-in consent) for staff exclusion & access control.",
        "mapped_features": ["Opt-in staff exclusion & VIP/restricted access"],
        "camtrack_module": "edge_core/privacy.py & clearcam_nvr.py",
    },
]


def get_repo_feature_map() -> dict[str, Any]:
    return {
        "total_repos": len(GITHUB_REPO_MAP),
        "repos": GITHUB_REPO_MAP,
        "colibri_hardware_verdict": {
            "can_run_local_vlm": True,
            "can_replace_30fps_yolox": False,
            "recommended_role": "Secondary snapshot verifier & local EN/TA/HI Copilot via coli serve (OpenAI API)",
        },
    }
