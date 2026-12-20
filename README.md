# CamTrack — Business Vision Intelligence

Edge-first, multi-tenant CCTV analytics SaaS that connects to existing RTSP/ONVIF cameras, runs AI detection locally on an `edge-agent/`, and delivers events, 15-second clips, and Telegram alerts to business owners.

## Repository Structure

- `backend/` — Flask + SQLAlchemy + Alembic + Flask-JWT-Extended + MySQL 8 + local S3-style `StorageBackend`
- `edge-agent/` — Standalone RTSP worker (test-only `MockDetector`, YOLOX `OnnxDetector`, ByteTrack-style tracker, zone geometry, 15s clip buffer, SQLite retry queue, 30s heartbeat)
- `edge_core/` — Shared RTSP stream testing, Fernet crypto, and open-source module catalog
- `frontend/` — React 18 + Vite + Tailwind + React Router + TanStack Query
- `docs/DECISIONS.md` — Architecture & licensing decisions

## Quick Start (Exact Steps)

1. **Configure `.env`**:
   ```powershell
   copy .env.example .env
   .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Set `FERNET_KEY` and a random `JWT_SECRET_KEY` in `.env`.

2. **Start MySQL 8, MediaMTX & Backend (`docker compose up`)**:
   ```powershell
   docker compose up -d --build
   ```

3. **Database migration and optional demo account**:
   Compose runs versioned Alembic upgrades before the backend starts. For an existing database, back up the database and ensure it is migration-managed first. Do not blindly stamp a schema created with `create_all`. To seed a local development database only:
   ```powershell
   $env:FLASK_APP = "backend.wsgi:app"
   $env:SKIP_CREATE_ALL = "1"
   $env:ENABLE_SCHEDULER = "false"
   .\.venv\Scripts\flask.exe db upgrade
   .\.venv\Scripts\python.exe -m backend.seed
   ```
   Demo credentials are for isolated testing only. Never seed demo users in production.

4. **Start the Sample RTSP Loop**:
   ```powershell
   .\scripts\publish_test_stream.ps1
   ```

5. **Start the Edge Agent**:
   ```powershell
   copy edge-agent\config.yaml.example edge-agent\config.yaml
   # Paste the Edge Agent API Key into edge-agent\config.yaml
   .\.venv\Scripts\python.exe edge-agent\agent.py --config edge-agent\config.yaml
   ```

6. **Open the Dashboard**:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.

## Model Licence Note
- **Zero Ultralytics/YOLO code** is used (AGPL-3.0 / commercial licence avoided).
- `edge-agent/detector.py` ships with `MockDetector` (OpenCV Apache-2.0) and `OnnxDetector` (`onnxruntime` MIT) designed for permissively licensed **YOLOX (Apache-2.0)** or **RF-DETR N/S/M/L (Apache-2.0)** ONNX exports.

## Running Tests
```powershell
.\.venv\Scripts\pytest.exe -v -m "not integration"
```
With MediaMTX + `publish_test_stream.ps1` running:
```powershell
.\.venv\Scripts\pytest.exe -v
```

## Live service monitoring (experimental pilot)

See [Product and pilot assessment](docs/PRODUCT_PILOT_ASSESSMENT.md). Configure one queue, service and exit zone on a single camera, plus a staff-side counter zone if needed. Restart the ONNX edge agent after adjusting zones. Open `/monitor` or Restaurant & Kitchen. The dashboard polls every 10 seconds and supports owner-approved threshold rules and POS/KDS CSV imports. It does not infer actual orders, employee productivity scores or churn from video. Backend deployments with an existing versioned database must apply `flask db upgrade` before starting the updated API. Do not run downgrade on live customer data.
