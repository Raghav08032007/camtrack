"""Flask application configuration loaded from environment variables."""

from datetime import timedelta
import os
from pathlib import Path
from cryptography.fernet import Fernet


class Config:
    """Base configuration."""

    SQLALCHEMY_DATABASE_URI: str = os.getenv(
        "DATABASE_URL",
        "mysql+pymysql://camtrack:camtrack@localhost:3307/camtrack",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False
    SQLALCHEMY_ENGINE_OPTIONS: dict = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }
    # Database connections kept open; a busy server with many request threads needs more than the default 5.
    if os.getenv("DB_POOL_SIZE"):
        SQLALCHEMY_ENGINE_OPTIONS["pool_size"] = int(os.environ["DB_POOL_SIZE"])
        SQLALCHEMY_ENGINE_OPTIONS["max_overflow"] = int(os.environ["DB_POOL_SIZE"])
    # How many https proxies stand in front of this server (the server kit sets 1). The visitor's address then comes
    # from the proxy. Leave it at 0 without a proxy: anyone could otherwise make up their address and dodge the limits.
    TRUSTED_PROXIES: int = int(os.getenv("TRUSTED_PROXIES", "0"))

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "")
    if not JWT_SECRET_KEY and os.getenv("FLASK_ENV") == "development":
        JWT_SECRET_KEY = "dev-insecure-jwt-key-change-me-32bytes-minimum!"
    ALLOW_PRIVATE_RTSP_IPS: bool = os.getenv("ALLOW_PRIVATE_RTSP_IPS", "true").lower() == "true"
    # Phase 12: let the server open camera addresses on itself (127.0.0.1). Tests and the local test relay only.
    ALLOW_LOOPBACK_CAMERAS: bool = os.getenv("ALLOW_LOOPBACK_CAMERAS", "false").lower() == "true"
    # Phase 12: wrong passwords allowed per account in the window before sign-in is refused for the rest of it
    LOGIN_MAX_FAILS: int = int(os.getenv("LOGIN_MAX_FAILS", "10"))
    LOGIN_FAIL_WINDOW_S: int = int(os.getenv("LOGIN_FAIL_WINDOW_S", "900"))
    RETENTION_SWEEP_MINUTES: int = int(os.getenv("RETENTION_SWEEP_MINUTES", "60"))
    # Phase 11: webhooks go only to public https addresses unless this is set (local development and tests only).
    WEBHOOK_ALLOW_PRIVATE: bool = os.getenv("WEBHOOK_ALLOW_PRIVATE", "false").lower() == "true"
    # Phase 11: requests a minute allowed per public API key.
    PUBLIC_API_RATE_PER_MIN: int = max(1, int(os.getenv("PUBLIC_API_RATE_PER_MIN", "120") or 120))
    JWT_ACCESS_TOKEN_EXPIRES: timedelta = timedelta(hours=12)
    JWT_REFRESH_TOKEN_EXPIRES: timedelta = timedelta(days=30)

    FERNET_KEY: str = os.getenv("FERNET_KEY", "")
    if not FERNET_KEY and os.getenv("FLASK_ENV") == "development":
        FERNET_KEY = Fernet.generate_key().decode("utf-8")

    STORAGE_DIR: str = os.getenv("STORAGE_DIR", "./storage")
    # Search in alert photos: the folder scripts/download_models.py --pictures fills, and how many processor cores it uses
    PICTURE_MODELS_DIR: str = os.getenv("PICTURE_MODELS_DIR", "") or str(Path(__file__).resolve().parents[2] / "picture_models")
    PICTURE_THREADS: int = int(os.getenv("PICTURE_THREADS", "0"))  # 0 = half of them, 4 at most
    # Largest request body accepted (an event with its snapshot and clip is a few MB). Bigger uploads get
    # 413, and the edge agent then resends the event without its clip instead of retrying forever.
    MAX_CONTENT_LENGTH: int = int(float(os.getenv("MAX_UPLOAD_MB", "64")) * 1024 * 1024)
    CAMERA_OFFLINE_SECONDS: int = int(os.getenv("CAMERA_OFFLINE_SECONDS", "90"))
    # Daily backup of the database, photos and clips (backend/app/backup.py). Best on another disk or a synced folder.
    BACKUP_ENABLED: bool = os.getenv("BACKUP_ENABLED", "true").lower() == "true"
    BACKUP_DIR: str = os.getenv("BACKUP_DIR", "./backups/auto")
    BACKUP_KEEP_DAYS: int = int(os.getenv("BACKUP_KEEP_DAYS", "14"))
    # A camera must stay down this long, with its shop PC online, before the owner is told
    CAMERA_DOWN_ALERT_SECONDS: int = int(os.getenv("CAMERA_DOWN_ALERT_SECONDS", "60"))
    ENABLE_SCHEDULER: bool = os.getenv("ENABLE_SCHEDULER", "true").lower() == "true"

    # Phase 4 alert channels. Links in alerts point at PUBLIC_APP_URL (empty = no link).
    PUBLIC_APP_URL: str = os.getenv("PUBLIC_APP_URL", "")
    # Where the shop downloads CamTrackSetup.exe (scripts/build_agent_exe.py --server ...). Empty = no button shown.
    WINDOWS_INSTALLER_URL: str = os.getenv("WINDOWS_INSTALLER_URL", "")
    # Telegram Bot API base (https://core.telegram.org/bots/api); configurable so tests can use a local fake.
    TELEGRAM_API_BASE: str = os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org")
    # Email: the operator's own SMTP sender. Empty SMTP_HOST = email channel unavailable.
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "")
    SMTP_SECURITY: str = os.getenv("SMTP_SECURITY", "starttls")  # starttls | ssl | none
    # Web push (RFC 8292 VAPID): base64url P-256 private key and a mailto: or https: contact.
    VAPID_PRIVATE_KEY: str = os.getenv("VAPID_PRIVATE_KEY", "")
    VAPID_SUBJECT: str = os.getenv("VAPID_SUBJECT", "")
    ENABLE_ALERT_WORKER: bool = os.getenv("ENABLE_ALERT_WORKER", "true").lower() == "true"
    # Phase 6 assistant. offline = built-in engine (no model, nothing leaves the server); local = an Ollama model;
    # claude = Anthropic's API, only for organisations that opted in to cloud AI (credentials: ANTHROPIC_API_KEY or
    # an `ant auth login` profile). Model ids are configuration; the default is from Anthropic's model docs.
    ASSISTANT_PROVIDER: str = os.getenv("ASSISTANT_PROVIDER", "offline")  # offline|hybrid|local|claude
    ASSISTANT_CLAUDE_MODEL: str = os.getenv("ASSISTANT_CLAUDE_MODEL", "claude-opus-5-6")
    ASSISTANT_CLAUDE_EFFORT: str = os.getenv("ASSISTANT_CLAUDE_EFFORT", "medium")
    ASSISTANT_CLAUDE_FALLBACKS: str = os.getenv("ASSISTANT_CLAUDE_FALLBACKS", "default")  # "" turns them off
    ASSISTANT_LOCAL_URL: str = os.getenv("ASSISTANT_LOCAL_URL", "http://127.0.0.1:11434")
    ASSISTANT_LOCAL_MODEL: str = os.getenv("ASSISTANT_LOCAL_MODEL", "")
    ASSISTANT_LOCAL_THINK: bool = os.getenv("ASSISTANT_LOCAL_THINK", "0") == "1"  # qwen3 reasoning first: slower
    ASSISTANT_LOCAL_TIMEOUT: float = float(os.getenv("ASSISTANT_LOCAL_TIMEOUT", "120"))
    ASSISTANT_MAX_TOOL_STEPS: int = int(os.getenv("ASSISTANT_MAX_TOOL_STEPS", "6"))
