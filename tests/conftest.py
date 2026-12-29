"""Pytest fixtures for multi-tenant CamTrack CRM."""

from pathlib import Path
import tempfile

import cv2
from cryptography.fernet import Fernet
import numpy as np
import pytest

from backend.app import create_app
from backend.app.extensions import db


@pytest.fixture(scope="session", autouse=True)
def sample_video():
    """samples/test.mp4 is not in git. On a fresh copy (such as GitHub's checks) draw a stand-in: a moving box."""
    path = Path(__file__).resolve().parents[1] / "samples" / "test.mp4"
    if path.exists():
        return
    path.parent.mkdir(exist_ok=True)
    part = path.with_name("test.part.mp4")
    out = cv2.VideoWriter(str(part), cv2.VideoWriter_fourcc(*"mp4v"), 15.0, (640, 360))
    for n in range(150):
        frame = np.full((360, 640, 3), (36, 39, 37), np.uint8)
        cv2.putText(frame, f"CamTrack Test Frame {n}", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (230, 230, 230), 2)
        x = 40 + n * 3
        cv2.rectangle(frame, (x, 120), (x + 80, 240), (0, 200, 120), -1)
        out.write(frame)
    out.release()
    part.replace(path)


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
