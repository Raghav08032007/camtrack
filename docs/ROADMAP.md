# CamTrack CCTV CRM — Reorganized Execution Roadmap

## Phase 1 (Completed)
- Multi-tenant JWT Auth (`organizations`, `users`, `sites`, `cameras`, `zones`, `events`, `alert_channels`, `edge_agents`, `audit_logs`)
- Standalone `edge-agent/` (`MockDetector` + `OnnxDetector`, MOG2 motion filter, `CentroidTracker`, polygon/line zones, 15s clip buffer, SQLite retry queue, 30s heartbeat / 90s offline sweeper)
- Telegram Bot API alerts with quiet hours
- React 18 + Vite + Tailwind + React Router + TanStack Query UI

## Phase 2 (Current) — Owner Intelligence, Highlights Reel & Tamper-Proof Evidence
- Multi-tenant **Daily Owner Report** (`GET /api/reports/daily`)
- **Morning Money-Leakage Score (0–100)** & Top 3 Causes (`GET /api/reports/leakage-score`)
- **60-Second Daily Highlights Reel (MP4)** (`GET /api/reports/highlights-reel`)
- **One-Tap Tamper-Proof Evidence Pack (ZIP + SHA-256 + Audit Log)** (`GET /api/events/<id>/evidence-pack`)
- Frontend `/reports` page + Evidence Pack download button on `/events`

## Phase 3 — "Ask Your Shop" Copilot, Plain-Language Search & Per-Site Learning
- Plain-language event search & `"Ask Your Shop"` copilot (`POST /api/copilot/ask`) with optional local `ollama/ollama` VLM
- Site Precision % analytics & per-site threshold tuning from 👍/👎 feedback

## Phase 4 — Vertical AI Packs & Privacy Controls
- Retail **Queue & Walk-Away Counter** (`POST /api/cameras/<id>/queue-check`)
- Factory **PPE & Safety Check** (`POST /api/cameras/<id>/safety-check`)
- Warehouse **ALPR Plate & OCR** (`POST /api/tools/alpr-ocr`) + **ONVIF LAN Discovery**
- Privacy-by-default **Face Blur** toggle per organization

## Phase 5 — POS Exception Matching, Spot Checks & Multi-Branch Benchmarks
- CSV / Petpooja / Tally billing exception matching tied to counter clips
- Scheduled AI Spot Checks (open-on-time, shutters down, hygiene)
- Cross-site outlet ranking & benchmarks

## Phase 6 — One-QR Installer Portal, WhatsApp & Production Hardening
- One-QR Installer Onboarding & Partner Commission Portal
- WhatsApp Business utility template delivery
- Alembic initial migration on MySQL 8 + production deployment hardening
