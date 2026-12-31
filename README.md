# CamTrack — Business Vision Intelligence

Edge-first, multi-tenant CCTV analytics SaaS that connects to existing RTSP/ONVIF cameras, runs AI detection locally on an `edge-agent/`, and delivers events, 15-second clips, and Telegram alerts to business owners.

## Repository Structure

- `backend/` — Flask + SQLAlchemy + Alembic + Flask-JWT-Extended + MySQL 8 + local S3-style `StorageBackend`
- `edge-agent/` — Standalone RTSP worker (test-only `MockDetector`, YOLOX `OnnxDetector`, ByteTrack-style tracker, zone geometry, 15s clip buffer, SQLite retry queue, 30s heartbeat)
- `edge_core/` — Shared RTSP stream testing, Fernet crypto, and open-source module catalog
- `frontend/` — React 18 + Vite + Tailwind + React Router + TanStack Query
- `docs/DECISIONS.md` — Architecture & licensing decisions

## Start on one computer (Windows)

Once `.env` is filled in, MySQL is running and the Python packages are installed (steps below), double-click
**`Start CamTrack.cmd`**. It checks the database, applies waiting updates after making a backup, builds the web pages when
needed and opens http://127.0.0.1:5050. Closing its window stops CamTrack. Only this computer can open it.

**Forgot a password?** Without email set up, run `.\.venv\Scripts\python.exe scripts\account.py reset-link EMAIL` on that
computer and open the link it prints. With email set up (`SMTP_*` and `PUBLIC_APP_URL` in `.env`), "Forgot password?" on
the sign-in page sends the link, and new owners confirm their address with a code.

## Run it on a public server

[docs/SERVER.md](docs/SERVER.md): one command on a rented Ubuntu or Debian server sets up https, automatic restarts, daily
backups and updates that undo themselves when they fail. The `docker-compose.yml` in this folder is for development only.

## Backups

The server makes an encrypted backup every day (database, alert photos and clips) in `BACKUP_DIR`, reads it back, and
keeps 14 days.

- **Keep a copy of `FERNET_KEY` outside this computer**, for example in a password manager. Without it no backup can be restored.
- Point `BACKUP_DIR` at another disk or a synced folder. A backup on the same disk does not survive a broken or stolen computer.
- `python scripts/backup.py now | status | check | drill`. `drill` restores the newest backup into a throwaway database and
  compares every row; run it monthly.
- To restore: create a new, empty MySQL database, set `RESTORE_DATABASE_URL` to it, run
  `python scripts/backup.py restore FILE --storage NEW_FOLDER`, then put the new database and folder in `.env`.
- After rotating the key, older backups still need the old key.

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
