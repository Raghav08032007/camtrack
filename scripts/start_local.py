"""Start CamTrack on this computer and open it in the browser ("Start CamTrack.cmd" runs this; closing the window stops it).

It checks the settings and the database, applies waiting database updates after a backup, rebuilds the web pages if
their source changed, and serves the app and the API at http://127.0.0.1:5050, reachable from this computer only. That
is also the server address to type into CamTrackSetup.exe on this computer.
"""

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend"
sys.path.insert(0, str(ROOT))


class StartError(Exception):
    """A problem to show in plain words."""


def say(text: str) -> None:
    print(text, flush=True)


def camtrack_answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=3) as res:
            return json.load(res).get("status") == "ok"
    except (OSError, ValueError):
        return False


def port_taken(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def web_is_stale(web: Path) -> bool:
    built = web / "dist" / "index.html"
    if not built.is_file():
        return True
    sources = [web / "index.html", *web.glob("*.js"), *web.glob("*.json")]
    for folder in ("src", "public"):
        sources += (web / folder).rglob("*")
    return any(p.is_file() and p.stat().st_mtime > built.stat().st_mtime for p in sources)


def build_web(web: Path) -> None:
    if not web_is_stale(web):
        return
    have_old = (web / "dist" / "index.html").is_file()
    npm = shutil.which("npm")
    if npm is None:
        if have_old:
            say("  The web pages changed but Node.js is not installed, so the older pages are shown.")
            return
        raise StartError("Node.js is needed once to build the web pages. Install it from https://nodejs.org, then start again.")
    say("  Building the web pages (about half a minute)...")
    if not (web / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=web, check=False, capture_output=True)
    done = subprocess.run([npm, "run", "build"], cwd=web, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        if not have_old:
            raise StartError("The web pages could not be built:\n" + (done.stderr or done.stdout)[-800:])
        say("  The new web pages could not be built, so the older ones are shown.")


def database_step(app) -> None:
    """Refuse a database that cannot be reached; back up and update one that is behind the code."""
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect
    from sqlalchemy.exc import OperationalError

    from backend.app.backup import backup_now
    from backend.app.extensions import db

    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    scripts = ScriptDirectory.from_config(cfg)
    with app.app_context():
        try:
            with db.engine.connect() as conn:
                current = MigrationContext.configure(conn).get_current_revision()
                tables = inspect(conn).get_table_names()
        except OperationalError as exc:
            code = exc.orig.args[0] if exc.orig is not None and exc.orig.args else None
            if code == 1045:
                raise StartError("MySQL refused the login in DATABASE_URL (file .env).") from None
            if code == 1049:
                raise StartError("The database named in DATABASE_URL (file .env) does not exist.") from None
            raise StartError("The database does not answer. Open Windows Services, start MySQL, then start CamTrack again.") from None
        finally:
            db.engine.dispose()
    if current == scripts.get_current_head():
        return
    if tables and current is None:
        raise StartError("This database has tables but was not made by CamTrack's updates. Nothing was changed.")
    if current is not None and current not in {s.revision for s in scripts.walk_revisions()}:
        raise StartError("This database is from a newer version of CamTrack than this folder. Nothing was changed.")
    if tables:
        say("  The database needs an update. Making a backup first...")
        say(f"  Backup: {backup_now(app)}")
    say("  Updating the database...")
    env = {**os.environ, "DATABASE_URL": app.config["SQLALCHEMY_DATABASE_URI"], "SKIP_CREATE_ALL": "1", "ENABLE_SCHEDULER": "false"}
    done = subprocess.run([sys.executable, "-m", "flask", "--app", "backend.wsgi:app", "db", "upgrade"], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    if done.returncode:
        raise StartError("The database update failed. Your backup is in the folder above.\n" + done.stderr[-600:])


def with_web(api, dist: Path):
    """One address for both: /api goes to the server, everything else to the built web pages."""
    from flask import Flask, send_from_directory
    from werkzeug.exceptions import NotFound

    web = Flask("camtrack_web", static_folder=None)

    @web.get("/")
    @web.get("/<path:name>")
    def page(name: str = "index.html"):
        try:
            res = send_from_directory(dist, name)
        except NotFound:
            if "." in name.rsplit("/", 1)[-1]:
                raise  # a missing file, not a page of the app
            name = "index.html"
            res = send_from_directory(dist, name)
        res.headers["Cache-Control"] = "public, max-age=31536000, immutable" if name.startswith("assets/") else "no-cache"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return res

    def site(environ, start_response):
        path = environ.get("PATH_INFO", "")
        return (api if path == "/api" or path.startswith("/api/") else web)(environ, start_response)

    return site


def log_to_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


def main() -> int:
    from dotenv import load_dotenv

    os.chdir(ROOT)
    port = int(os.environ.get("CAMTRACK_PORT", "5050"))
    url = f"http://127.0.0.1:{port}"
    show = (lambda: None) if os.environ.get("CAMTRACK_NO_BROWSER") == "1" else (lambda: webbrowser.open(url))
    say("CamTrack")
    try:
        if camtrack_answers(url):
            say(f"  CamTrack is already running at {url}")
            show()
            return 0
        if port_taken(port):
            raise StartError(f"Another program is using port {port}. Close it, then start CamTrack again.")
        if not (ROOT / ".env").is_file():
            raise StartError("The settings file .env is missing. Copy .env.example to .env and fill it in (see README.md).")
        load_dotenv(ROOT / ".env")
        os.environ["SKIP_CREATE_ALL"] = "1"
        from werkzeug.serving import make_server

        from backend.app import backup, create_app

        say("  Checking the database...")
        database_step(create_app({"ENABLE_SCHEDULER": False}))
        build_web(WEB)
        log_to_file(ROOT / "local" / "server.log")
        app = create_app()
        server = make_server("127.0.0.1", port, with_web(app, WEB / "dist"), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        info = backup.status(app)
    except StartError as exc:
        say(f"\n  CamTrack could not start: {exc}")
        return 1
    except Exception as exc:
        logging.getLogger("camtrack.start").exception("Start failed")
        say(f"\n  CamTrack could not start ({type(exc).__name__}: {str(exc)[:300]})")
        return 1
    say(f"\n  CamTrack is running: {url}")
    say(f"  Server address for CamTrackSetup.exe on this computer: {url}")
    say(f"  Last backup (UTC): {info['newest'] or 'none yet; the first is made in about 3 minutes'}")
    if info["last_error"]:
        say(f"  WARNING, the last backup failed: {info['last_error']}")
    say("\n  Keep this window open. Close it, or press Ctrl+C, to stop CamTrack.")
    show()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        say("  Stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
