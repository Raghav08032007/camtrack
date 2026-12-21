"""Phase 16 tests: Fleet & Dashcam Safety, Detection-Pack Marketplace & Credits, SOC 2 / ISO 27001 Readiness."""

import json
import os
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db


@pytest.fixture()
def app():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "camtrack-dev-jwt-secret-key-at-least-32-bytes",
            "ENABLE_SCHEDULER": False,
            "STORAGE_DIR": tmp_dir,
        }
        application = create_app(cfg)
        with application.app_context():
            _db.create_all()
            yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_login(client, suffix="16"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase16 Org {suffix}",
        "name": "Owner",
        "email": f"owner16{suffix}@test.com",
        "password": "password123",
        "business_type": "warehouse",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner16{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_pwa_manifest_and_edge_installer_files_exist():
    assert os.path.isfile("frontend/public/manifest.webmanifest")
    assert os.path.isfile("scripts/install_edge.ps1")
