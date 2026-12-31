"""Start a throwaway CamTrack backend for browser end-to-end tests (SQLite file DB, random keys, port 5050).

Used by frontend/playwright.config.js. Never point this at real data.
"""

import json
import os
import sys
import tempfile
import threading
import time
from email import message_from_bytes
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryptography.fernet import Fernet  # noqa: E402

from backend.app import create_app  # noqa: E402
from scripts.fake_smtp import FakeMail  # noqa: E402

MAIL = FakeMail() if os.environ.get("E2E_MAIL") else None  # with it, new owners must confirm their email
FAKE_TELEGRAM_PORT = int(os.environ.get("E2E_FAKE_TELEGRAM_PORT", "5061"))


def start_fake_telegram() -> str:
    """A local stand-in for the Telegram Bot API (same paths and answers as core.telegram.org/bots/api describes).
    It records each call with the time it arrived; GET /_received returns the record. Not delivery to a phone."""
    received: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, payload: dict, status: int = 200) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path == "/_received":
                return self._answer({"received": received})
            if self.path == "/_mail":
                return self._answer({"mail": [{"to": m.rcpt, "subject": m["Subject"], "text": m.get_body(("plain",)).get_content()}
                                              for m in (MAIL.messages if MAIL else [])]})
            if self.path in ("/_mail/refuse", "/_mail/accept") and MAIL:
                MAIL.refuse = self.path.endswith("refuse")
                return self._answer({"ok": True})
            if "/getUpdates" in self.path:
                return self._answer({"ok": True, "result": [{"update_id": 1, "message": {
                    "chat": {"id": 424242, "type": "private", "first_name": "E2E Owner"}}}]})
            return self._answer({"ok": False, "description": "Not Found"}, 404)

        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            ctype = self.headers.get("Content-Type", "")
            fields: dict = {}
            if ctype.startswith("multipart/"):
                msg = message_from_bytes(f"Content-Type: {ctype}\r\n\r\n".encode() + body, policy=email_policy)
                for part in msg.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    fields[name] = ({"file": part.get_filename(), "bytes": len(part.get_payload(decode=True) or b"")}
                                    if part.get_filename() else part.get_content())
            elif body:
                fields = json.loads(body)
            method = self.path.rsplit("/", 1)[-1]
            received.append({"method": method, "at": time.time(), "fields": fields})
            self._answer({"ok": True, "result": {"message_id": len(received)}})

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", FAKE_TELEGRAM_PORT), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{FAKE_TELEGRAM_PORT}"


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="camtrack-e2e-"))
    os.environ["FLASK_ENV"] = "development"
    app = create_app({
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp / 'e2e.db').as_posix()}",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "JWT_SECRET_KEY": os.urandom(32).hex(),
        "STORAGE_DIR": str(tmp / "storage"),
        "ENABLE_SCHEDULER": False,
        "TELEGRAM_API_BASE": start_fake_telegram(),
        "PUBLIC_APP_URL": "http://127.0.0.1:5173",
        "WEBHOOK_ALLOW_PRIVATE": True,
        "ALLOW_LOOPBACK_CAMERAS": True,  # test only: the camera relay runs on 127.0.0.1  # test only: the browser test's webhook receiver is on 127.0.0.1
        # The suite signs up many shops and loads many pages from one address within a minute; every page load calls
        # /api/auth/me, which shares the 30-per-minute sign-in limit. The limiter stays on, just with test headroom.
        "RATE_LIMIT_MAX_REQUESTS": 600,
        # Every spec pairs a shop PC from this one address; the 10-per-5-minutes guard against guessing codes would
        # refuse the later specs. Same guard, test headroom.
        "PAIR_MAX_PER_WINDOW": 200,
        **(MAIL.settings if MAIL else {}),
    })
    from backend.app.alerts import start_worker

    start_worker(app, every_s=0.5)  # the background sender (normally started with the scheduler)
    print(f"E2E backend data in {tmp}", flush=True)
    app.run(host="127.0.0.1", port=int(os.environ.get("E2E_BACKEND_PORT", "5050")), debug=False, use_reloader=False)
