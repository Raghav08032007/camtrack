"""Flask application configuration loaded from environment variables."""

from datetime import timedelta
import os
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

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "")
    if not JWT_SECRET_KEY and os.getenv("FLASK_ENV") == "development":
        JWT_SECRET_KEY = "dev-insecure-jwt-key-change-me-32bytes-minimum!"
    ALLOW_PRIVATE_RTSP_IPS: bool = os.getenv("ALLOW_PRIVATE_RTSP_IPS", "true").lower() == "true"
    JWT_ACCESS_TOKEN_EXPIRES: timedelta = timedelta(hours=12)
    JWT_REFRESH_TOKEN_EXPIRES: timedelta = timedelta(days=30)

    FERNET_KEY: str = os.getenv("FERNET_KEY", "")
    if not FERNET_KEY and os.getenv("FLASK_ENV") == "development":
        FERNET_KEY = Fernet.generate_key().decode("utf-8")

    STORAGE_DIR: str = os.getenv("STORAGE_DIR", "./storage")
    CAMERA_OFFLINE_SECONDS: int = int(os.getenv("CAMERA_OFFLINE_SECONDS", "90"))
    ENABLE_SCHEDULER: bool = os.getenv("ENABLE_SCHEDULER", "true").lower() == "true"
