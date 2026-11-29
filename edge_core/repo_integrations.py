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
        "status": "optional_local_vlm",
        "how_it_works": "Runs quantized VLMs/LLMs via NVMe+RAM+GPU (coli serve OpenAI-compatible API).",
        "mapped_features": [
            "Secondary snapshot verification (PPE, fire, false-alarm filter)",
            "Offline EN / TA / HI Owner Copilot & morning summaries",
        ],
        "camtrack_module": "edge_core/copilot.py (optional COLIBRI_BASE_URL)",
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
