"""Flask application factory with JWT, Alembic migrations, Storage, and 90s offline sweeper."""

import os
import sys
from datetime import datetime, timedelta
from typing import Optional

from flask import Flask
from flask_cors import CORS

from backend.app.account_email import account_bp
from backend.app.accuracy_routes import accuracy_bp
from backend.app.event_search import events_bp
from backend.app.live_view import live_bp
from backend.app.auth_routes import auth_bp
from backend.app.billing_routes import billing_bp
from backend.app.clearcam_routes import clearcam_bp
from backend.app.config import Config
from backend.app.edge_routes import edge_bp
from backend.app.enterprise_routes import enterprise_bp
from backend.app.extensions import db, jwt, migrate, scheduler as bg_scheduler
from backend.app.industrial_routes import industrial_bp
from backend.app.mfa_routes import mfa_bp
from backend.app.openapi_routes import openapi_bp
from backend.app.ops_routes import ops_bp
from backend.app.partner_routes import partner_bp
from backend.app.report_routes import reports_bp
from backend.app.routes import api_bp
from backend.app.scheduler import alert_offline_cameras, alert_offline_sites, mark_stale_cameras_offline
from backend.app.operational_routes import operational_bp
from backend.app.storage import LocalStorageBackend
from backend.app.vertical_routes import vertical_bp


def _tune_sqlite(app: Flask) -> None:
    """SQLite only (tests, quick local trials): readers keep working while a request writes (WAL), and a
    request waits up to 30 s for a lock instead of failing after 5 s. MySQL is not affected."""
    if not str(app.config.get("SQLALCHEMY_DATABASE_URI", "")).startswith("sqlite"):
        return
    from sqlalchemy import event

    with app.app_context():
        engine = db.engine

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


def is_flask_db_command(argv: list[str]) -> bool:
    """True for `flask db ...`, also with options first (`flask --app backend.app:create_app db upgrade`)."""
    args, i = list(argv[1:]), 0
    while i < len(args):
        arg = args[i]
        if arg in ("--app", "-A", "--env-file", "-e"):
            i += 2
        elif arg.startswith("-"):
            i += 1
        else:
            return arg == "db"
    return False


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

    proxies = int(app.config.get("TRUSTED_PROXIES", 0))
    if proxies:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    CORS(app, resources={r"/api/*": {"origins": "*"}})

    db.init_app(app)
    _tune_sqlite(app)
    migrate.init_app(app, db)
    jwt.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(mfa_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(edge_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(vertical_bp)
    app.register_blueprint(ops_bp)
    app.register_blueprint(operational_bp)
    app.register_blueprint(partner_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(enterprise_bp)
    app.register_blueprint(openapi_bp)
    app.register_blueprint(industrial_bp)
    app.register_blueprint(clearcam_bp)
    from backend.app.onboarding_routes import onboarding_bp
    app.register_blueprint(onboarding_bp)
    app.register_blueprint(accuracy_bp)
    from backend.app.alert_routes import alerts_bp
    app.register_blueprint(alerts_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(live_bp)
    from backend.app.assistant import assistant_bp
    app.register_blueprint(assistant_bp)
    from backend.app.advisor_routes import advisor_bp
    app.register_blueprint(advisor_bp)
    from backend.app.exceptions_routes import exceptions_bp
    app.register_blueprint(exceptions_bp)
    from backend.app.search_vehicle_routes import search_bp, vehicles_bp
    app.register_blueprint(search_bp)
    app.register_blueprint(vehicles_bp)
    from backend.app.branches import branches_bp, guard_request
    app.register_blueprint(branches_bp)
    from backend.app.privacy import privacy_bp
    app.register_blueprint(privacy_bp)
    from backend.app.billing import subscriptions_bp
    app.register_blueprint(subscriptions_bp)  # Phase 12: Razorpay Subscriptions (replaces the one-off order route)
    from backend.app.pilot import pilot_bp, record_activity, reset_caches as reset_pilot_caches
    reset_pilot_caches()
    app.register_blueprint(pilot_bp)  # Phase 13: pilot enrolment, scorecard, check-ins and the shop's report
    app.after_request(record_activity)  # Phase 13: which days each login used the app, only during a pilot
    from backend.app import netsafety

    netsafety.install(app)  # Phase 12: every camera address the server opens is checked first (SSRF)
    from backend.app.roles import guard_request as role_guard

    app.before_request(role_guard)  # Phase 12: one role policy for every endpoint, closed by default
    app.before_request(guard_request)  # Phase 11: branch-limited logins reach only branch-scoped endpoints
    from backend.app.public_api import integrations_bp, v1_bp
    app.register_blueprint(v1_bp)
    app.register_blueprint(integrations_bp)

    from backend.app.validation import BadInput, MissingInput

    @app.errorhandler(BadInput)
    def _bad_input(err: BadInput):
        from flask import jsonify
        return jsonify({"error": err.message, "reason_code": "INVALID_INPUT", "field": err.field}), 400

    @app.errorhandler(MissingInput)
    def _missing_input(err: MissingInput):
        from flask import jsonify
        return jsonify({
            "error": f"'{err.field}' is required (no default is assumed for measured or owner-supplied values)",
            "reason_code": "MISSING_INPUT",
            "field": err.field,
        }), 400

    _rate_buckets: dict[str, list[float]] = {}

    @app.before_request
    def _enforce_rate_limit():
        if not app.config.get("RATE_LIMIT_ENABLED", not app.config.get("TESTING", False)):
            return None
        import time
        from flask import jsonify, request

        path = request.path
        if not (path.startswith("/api/auth/") or path.startswith("/api/vision/") or path == "/api/assistant/chat"):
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
        from edge_core.feature_registry import disabled_feature_for_path

        feat = disabled_feature_for_path(request.path)
        if feat is not None:
            # DISABLED / NOT_FEASIBLE features are unreachable: answer exactly like a missing route.
            return jsonify({
                "error": "Not found",
                "reason_code": "FEATURE_DISABLED",
                "feature_id": feat["id"],
                "status": str(feat.get("status", "DISABLED")).upper(),
            }), 404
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

    # MySQL schemas are managed only by migrations (`flask db upgrade`). Auto-creating tables there
    # hides missing columns (create_all never alters existing tables) and races `flask db` commands.
    running_flask_db = is_flask_db_command(sys.argv)
    is_sqlite = str(app.config.get("SQLALCHEMY_DATABASE_URI", "")).startswith("sqlite")
    auto_create = os.getenv("AUTO_CREATE_TABLES") == "1" or is_sqlite
    if os.getenv("SKIP_CREATE_ALL") != "1" and auto_create and not running_flask_db:
        with app.app_context():
            db.create_all()

    should_start_scheduler = (
        not app.config.get("TESTING", False)
        and app.config.get("ENABLE_SCHEDULER", True)
        and (not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true")
    )
    if should_start_scheduler and not bg_scheduler.running:
        # While this server was off, no shop PC could report. Give each one time to do so before judging it, or every
        # restart longer than CAMERA_OFFLINE_SECONDS would tell every customer that their shop is offline.
        judge_from = datetime.now() + timedelta(seconds=int(app.config.get("CAMERA_OFFLINE_SECONDS", 90)))
        bg_scheduler.add_job(
            func=mark_stale_cameras_offline,
            args=[app],
            trigger="interval",
            seconds=30,
            next_run_time=judge_from,
            id="offline_camera_sweeper",
            replace_existing=True,
        )
        bg_scheduler.add_job(
            func=alert_offline_sites,
            args=[app],
            trigger="interval",
            seconds=30,
            next_run_time=judge_from,
            id="offline_site_alerts",
            replace_existing=True,
        )
        bg_scheduler.add_job(
            func=alert_offline_cameras,
            args=[app],
            trigger="interval",
            seconds=30,
            next_run_time=judge_from,
            id="offline_camera_alerts",
            replace_existing=True,
        )
        from backend.app.scheduler import send_scheduled_reports

        bg_scheduler.add_job(
            func=send_scheduled_reports,
            args=[app],
            trigger="interval",
            minutes=5,
            id="scheduled_reports",
            replace_existing=True,
        )
        from backend.app import privacy

        privacy.schedule(bg_scheduler, app)  # Phase 12: footage past the shop's retention is deleted every hour
        from backend.app import backup

        backup.schedule(bg_scheduler, app)
        from backend.app import picture_search

        picture_search.schedule(bg_scheduler, app)
        bg_scheduler.start()
        if app.config.get("ENABLE_ALERT_WORKER", True):
            from backend.app.alerts import start_worker

            start_worker(app)

    return app
