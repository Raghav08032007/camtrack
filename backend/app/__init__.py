"""Flask application factory with JWT, Alembic migrations, Storage, and 90s offline sweeper."""

import os
from typing import Optional

from flask import Flask
from flask_cors import CORS

from backend.app.auth_routes import auth_bp
from backend.app.billing_routes import billing_bp
from backend.app.clearcam_routes import clearcam_bp
from backend.app.config import Config
from backend.app.edge_routes import edge_bp
from backend.app.efficiency_routes import efficiency_bp
from backend.app.enterprise_routes import enterprise_bp
from backend.app.extensions import db, jwt, migrate, scheduler as bg_scheduler
from backend.app.farming40_routes import farming40_bp
from backend.app.industrial30_routes import industrial30_bp
from backend.app.industrial_routes import industrial_bp
from backend.app.mfa_routes import mfa_bp
from backend.app.openapi_routes import openapi_bp
from backend.app.ops_routes import ops_bp
from backend.app.owner_watch_routes import owner_watch_bp
from backend.app.pack20_routes import pack20_bp
from backend.app.partner_routes import partner_bp
from backend.app.report_routes import reports_bp
from backend.app.retail30_routes import retail30_bp
from backend.app.routes import api_bp
from backend.app.scheduler import mark_stale_cameras_offline
from backend.app.operational_routes import operational_bp
from backend.app.services30_routes import services30_bp
from backend.app.services_routes import services_bp
from backend.app.storage import LocalStorageBackend
from backend.app.pain_routes import pain_bp
from backend.app.vertical_routes import vertical_bp
from backend.app.verticals_routes import verticals_bp


def create_app(test_config: Optional[dict] = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    if not app.config.get("FERNET_KEY"):
        raise RuntimeError("FERNET_KEY environment variable is required")

    if not app.config.get("TESTING", False) and os.getenv("FLASK_ENV") != "development":
        jwt_key = app.config.get("JWT_SECRET_KEY", "")
        if not jwt_key or len(jwt_key) < 32 or jwt_key.startswith("dev-insecure"):
            raise RuntimeError("A strong JWT_SECRET_KEY (>=32 chars) is required in production")

    app.config["STORAGE"] = LocalStorageBackend(app.config.get("STORAGE_DIR", "./storage"))

    CORS(app, resources={r"/api/*": {"origins": "*"}})

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(mfa_bp)
    app.register_blueprint(edge_bp)
    app.register_blueprint(efficiency_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(pain_bp)
    app.register_blueprint(vertical_bp)
    app.register_blueprint(verticals_bp)
    app.register_blueprint(ops_bp)
    app.register_blueprint(owner_watch_bp)
    app.register_blueprint(operational_bp)
    app.register_blueprint(partner_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(enterprise_bp)
    app.register_blueprint(openapi_bp)
    app.register_blueprint(pack20_bp)
    app.register_blueprint(retail30_bp)
    app.register_blueprint(industrial_bp)
    app.register_blueprint(industrial30_bp)
    app.register_blueprint(services_bp)
    app.register_blueprint(services30_bp)
    app.register_blueprint(farming40_bp)
    app.register_blueprint(clearcam_bp)

    _rate_buckets: dict[str, list[float]] = {}

    @app.before_request
    def _enforce_rate_limit():
        if not app.config.get("RATE_LIMIT_ENABLED", not app.config.get("TESTING", False)):
            return None
        import time
        from flask import jsonify, request

        path = request.path
        if not (path.startswith("/api/auth/") or path.startswith("/api/vision/")):
            return None
        limit = int(app.config.get("RATE_LIMIT_MAX_REQUESTS", 30))
        window = float(app.config.get("RATE_LIMIT_WINDOW_SEC", 60.0))
        ip = request.remote_addr or "unknown"
        key = f"{ip}:{path.split('/')[2]}"
        now = time.time()
        hits = [t for t in _rate_buckets.get(key, []) if now - t < window]
        if len(hits) >= limit:
            return jsonify({"error": "Rate limit exceeded", "reason_code": "RATE_LIMITED"}), 429
        hits.append(now)
        _rate_buckets[key] = hits
        return None

    @app.before_request
    def _enforce_feature_registry():
        if app.config.get("TESTING", False) and not app.config.get("ENFORCE_FEATURE_REGISTRY", False):
            return None
        from flask import jsonify, request
        from edge_core.feature_registry import load_feature_registry, VISIBLE_STATUSES

        path = request.path
        for feat in load_feature_registry()["features"]:
            prefix = feat.get("backend_prefix")
            st = str(feat.get("status", "DISABLED")).upper()
            if prefix and path.startswith(prefix) and st not in VISIBLE_STATUSES:
                return jsonify({
                    "error": f"Feature '{feat['name']}' is currently {st}.",
                    "reason_code": "FEATURE_DISABLED",
                    "feature_id": feat["id"],
                    "status": st,
                }), 403
        return None

    @app.before_request
    def _reject_production_simulation():
        from flask import jsonify, request
        if app.config.get("TESTING", False) or not request.path.startswith("/api/"):
            return None
        body = request.get_json(silent=True) if request.is_json else None
        if isinstance(body, dict) and any(str(key).startswith("simulate_") and value is True for key, value in body.items()):
            return jsonify({"error": "Simulated analytics are disabled outside test mode; use live monitoring", "reason_code": "SIMULATION_DISABLED"}), 403
        return None

    @app.after_request
    def _add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com;")
        return response

    if os.getenv("SKIP_CREATE_ALL") != "1":
        with app.app_context():
            db.create_all()

    should_start_scheduler = (
        not app.config.get("TESTING", False)
        and app.config.get("ENABLE_SCHEDULER", True)
        and (not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true")
    )
    if should_start_scheduler and not bg_scheduler.running:
        bg_scheduler.add_job(
            func=mark_stale_cameras_offline,
            args=[app],
            trigger="interval",
            seconds=30,
            id="offline_camera_sweeper",
            replace_existing=True,
        )
        bg_scheduler.start()

    return app
