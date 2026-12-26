"""Pytest fixtures for multi-tenant CamTrack CRM."""

from pathlib import Path
import tempfile
from cryptography.fernet import Fernet
import pytest

from backend.app import create_app
from backend.app.extensions import db


@pytest.fixture()
def app():
    fernet_key = Fernet.generate_key().decode("utf-8")
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "FERNET_KEY": fernet_key,
                "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-bytes-long",
                "STORAGE_DIR": str(Path(tmp_dir) / "storage"),
                "ENABLE_SCHEDULER": False,
                "ALLOW_LOOPBACK_CAMERAS": True,  # the tests' fake cameras run on 127.0.0.1
            }
        )
        with test_app.app_context():
            db.create_all()
            yield test_app
            hub = test_app.extensions.get("live_hub")
            if hub is not None:  # end live-view readers so no test leaves a camera open
                hub.stop_all(timeout=5)
            db.session.remove()
            db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()
