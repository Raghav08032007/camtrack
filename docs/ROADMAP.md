# CamTrack AI — 10-Phase Master Roadmap, Competitor Gaps & Marketplace Rating

**Positioning:** *CamTrack AI — Turn Your Existing CCTV Cameras into Intelligent Business Insights.*  
**Target Beachhead:** Indian MSME Restaurants & Retail (e.g., Trichy & Coimbatore), expanding on one common Business Requirement Engine across industries.

---

## 1. 10-Phase Execution Roadmap

| Phase | Focus Area | Key Deliverables | Current Status |
| :---: | :--- | :--- | :--- |
| **1** | **Project Audit & Architecture** | Truth audit (`features.yaml`), feature registry gating, tenant isolation, recording ACLs, `pyotp`, production JWT/Fernet guards | ✅ Completed |
| **2** | **Camera & Edge AI Foundation** | RTSP/HTTP/ONVIF, `yolox_nano.onnx` & `yolox_s.onnx` (Apache-2.0) raw decode + NMS, `ByteTracker`, 7 core analyzers, non-blocking `PostEventClipRecorder`, offline SQLite retry queue | 🟡 Core Implemented (needs real multi-stream RTSP soak) |
| **3** | **Business Requirement Engine** | Owner-configured monitoring rules (`/api/operational/rules`), metric thresholds, cooldowns, deduplication, stale-data handling (`/monitor`) | 🟡 Core Implemented |
| **4** | **Restaurant AI Solution** | `ServiceFlowAnalyzer` (queue depth, wait time, counter occupancy, potential missed-service journeys), live `/monitor` cockpit | 🟡 Partially Implemented (needs labelled restaurant clips) |
| **5** | **Business System Integrations** | POS/KDS CSV import (`order_id,accepted_at,delivered_at`), POS-to-counter human-review matching; live Petpooja/CRM/WhatsApp pending APIs | 🟡 CSV Implemented |
| **6** | **Multi-Industry AI Modules** | Retail, Manufacturing, Warehouses, Healthcare, Education, Agriculture built on the shared Requirement Engine | 🟡 Experimental |
| **7** | **Advanced Vision AI** | Consent-gated dataset collector (`dataset_collector.py`), Label Studio export, Apache-2.0 YOLOX/RF-DETR evaluation & SHA-256 registry | ⬜ Planned (awaiting real labelled site footage) |
| **8** | **Intelligent Business Copilot** | Opt-in Gemini / local Colibri VLM copilot, audit-logged frame egress, EN/TA/HI owner daily reports | 🟡 Opt-In Implemented |
| **9** | **SaaS Commercialization** | 4-tier camera limits, Razorpay sandbox webhooks, WhatsApp setup guide, EN/TA/HI Owner-First Dashboard, CI + Alembic MySQL/SQLite migrations | 🟡 Partially Implemented |
| **10** | **Production Validation & Launch** | 3–5 physical restaurant pilots, precision/recall >= 85%, <= 5 false alerts/cam/day, 2h 4-stream MediaMTX soak, Playwright E2E | ⬜ Pending |

---

## 2. Competitor Features We Do NOT Have Yet (Gaps vs. Solink, PreciTaste, Vionvision, Savi, Graeon)

| Competitor Capability | Status in CamTrack | Action Plan |
| :--- | :--- | :--- |
| **Live Bidirectional POS / KDS APIs** (Solink, PreciTaste) | Missing (only CSV import exists) | Integrate one authorized Indian restaurant POS/KDS API (e.g., Petpooja) during Phase 5 pilots. |
| **Trained Vertical Vision Models** (PreciTaste food accuracy, PPE) | Missing (COCO-80 person/vehicle only) | Collect consented footage in Phase 7, label in CVAT/Label Studio, train Apache-2.0 YOLOX/RF-DETR. |
| **Non-Blocking 15s Post-Event Clip + 24/7 Cloud/NVR Scrubbing** (Solink) | Partial (rolling pre-event + ring buffer class exist; post-event capture pauses live loop) | Move post-event MP4 encoding to a background worker thread without blocking frame inference. |
| **Hardware-Accelerated Multi-Stream Decoding** (NVDEC / DeepStream) | Missing (`CPUExecutionProvider` only) | Benchmark `onnxruntime-gpu` / TensorRT on edge GPU hardware (NVIDIA/Jetson) for 8–16+ streams. |
| **Live WhatsApp Business & Razorpay Production Billing** | Disabled (needs Meta WABA + KYC) | Activate behind feature flags once Meta Business & Razorpay KYC are approved. |
| **Native Mobile App & Automated SOC 2 / SAML SSO** | Out of scope for MVP | Use mobile-first PWA + Telegram/Web Push until enterprise revenue justifies native/SSO. |

---

## 3. Marketplace Rating Out of 100 (Honest Assessment)

| Dimension | Score (/100) | Honest Justification |
| :--- | :---: | :--- |
| **Market Demand & Problem Fit** | **88 / 100** | Solink, PreciTaste, Vionvision, Savi, and Tata 1mg prove businesses pay for camera-to-operations intelligence; Indian MSMEs need an affordable, existing-CCTV, EN/TA/HI solution. |
| **Core Architecture & Multi-Tenancy** | **84 / 100** | Clean Flask + MySQL/SQLite, Alembic migrations, tenant-scoped media ACLs, Fernet secrets, `features.yaml` truth gating, and retired fake schedulers. |
| **Edge AI & Real-Video Readiness** | **62 / 100** | YOLOX preprocessing/NMS and `ServiceFlowAnalyzer` work on `samples/test.mp4`, **but** zero labelled restaurant/retail ground-truth validation or multi-stream RTSP soak exists yet. |
| **Integrations & Monetization Readiness** | **58 / 100** | POS CSV import and tier camera limits work, but live POS APIs, WhatsApp Cloud delivery, and live Razorpay billing are not yet connected. |
| **UI / UX & Owner Simplicity** | **82 / 100** | Owner-First 3-question Dashboard, `/monitor`, EN/TA/HI support, and clear Experimental/Disabled separation. |
| **OVERALL VIABILITY & READINESS** | **74 / 100** | **Strong commercial idea worth pursuing — NOT yet ready for blind mass launch.** Proceed by running **3–5 consented restaurant pilots** in Trichy/Coimbatore first instead of building more speculative modules. |
