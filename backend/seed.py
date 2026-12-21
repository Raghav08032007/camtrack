"""Seed a demo organization, owner user, site, camera, intrusion zone, and edge agent."""

import os
import secrets
from werkzeug.security import generate_password_hash

from backend.app import create_app
from backend.app.edge_routes import hash_api_key
from backend.app.extensions import db
from backend.app.models import Camera, EdgeAgent, Organization, Site, User, Zone
from edge_core.crypto import encrypt_secret, mask_rtsp_url


def seed() -> None:
    if os.getenv("FLASK_ENV") != "development" and os.getenv("CAMTRACK_ALLOW_DEMO_SEED") != "1":
        raise SystemExit("Refusing to seed demo users: set FLASK_ENV=development (local only).")
    app = create_app({"ENABLE_SCHEDULER": False})
    with app.app_context():
        existing = User.query.filter_by(email="demo@camtrack.local").first()
        if existing:
            print("Demo org already seeded (demo@camtrack.local / demo1234)")
            return

        org = Organization(name="Demo Retail Store", business_type="retail")
        db.session.add(org)
        db.session.flush()

        owner = User(
            organization_id=org.id,
            email="demo@camtrack.local",
            name="Demo Owner",
            password_hash=generate_password_hash("demo1234"),
            role="owner",
        )
        db.session.add(owner)

        site = Site(organization_id=org.id, name="Main Storefront", address="Bengaluru")
        db.session.add(site)
        db.session.flush()

        raw_key = os.getenv("DEMO_EDGE_API_KEY", f"ct_{secrets.token_urlsafe(18)}")
        agent = EdgeAgent(
            organization_id=org.id,
            site_id=site.id,
            name="Edge Box #1",
            api_key_hash=hash_api_key(raw_key),
        )
        db.session.add(agent)
        db.session.flush()

        rtsp_url = "rtsp://localhost:8554/test"
        cam = Camera(
            organization_id=org.id,
            site_id=site.id,
            edge_agent_id=agent.id,
            name="Entrance Test Cam",
            rtsp_url_encrypted=encrypt_secret(rtsp_url, app.config["FERNET_KEY"]),
            rtsp_url_masked=mask_rtsp_url(rtsp_url),
            status="offline",
        )
        db.session.add(cam)
        db.session.flush()

        zone = Zone(
            organization_id=org.id,
            camera_id=cam.id,
            name="Entrance Intrusion Zone",
            type="intrusion",
            polygon_json=[
                {"x": 0.1, "y": 0.1},
                {"x": 0.9, "y": 0.1},
                {"x": 0.9, "y": 0.9},
                {"x": 0.1, "y": 0.9},
            ],
            schedule_json={"always": True},
        )
        db.session.add(zone)
        db.session.commit()

        print("Seeded Demo Org:")
        print("  Email: demo@camtrack.local | Password: demo1234")
        print(f"  Edge Agent API Key: {raw_key}")


if __name__ == "__main__":
    seed()
