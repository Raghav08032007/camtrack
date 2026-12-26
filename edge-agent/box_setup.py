"""CamTrack Box first-boot page and agent supervisor (Phase 11).

The box has no screen. After it is plugged in, the installer opens http://camtrack-box.local:8090 (or the box's IP)
on a phone on the same network, types the setup PIN printed on the box label and the 6-character pairing code from
the CamTrack app, and the box pairs itself. From then on this process runs the edge agent and restarts it if it stops.

Safety:
- Pairing needs the PIN (compared in constant time). After 5 wrong PINs the form locks for 10 minutes.
- The page never shows the box's API key or any camera address or password.
- Once paired, the form is gone; to pair again, delete the box in the app and reset the box (remove the config).
- Without a PIN file the box refuses to pair (it fails closed).

Standard library only, plus the agent's own pairing function.
"""

from __future__ import annotations

import argparse
import hmac
import html
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlsplit

logger = logging.getLogger("camtrack.box")

MAX_PIN_TRIES = 5
LOCK_SECONDS = 600
CODE_RX = re.compile(r"^[A-Z0-9]{6}$")


def _read_yaml(path: Path) -> dict[str, Any]:
    import yaml

    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


class Box:
    def __init__(self, config: Path, pin_file: Path, server: str, run_agent: bool, allow_http: bool = False,
                 agent_cmd: Optional[list[str]] = None):
        self.config, self.pin_file, self.default_server = config, pin_file, server.rstrip("/")
        self.run_agent, self.allow_http = run_agent, allow_http
        self.agent_cmd = agent_cmd or [sys.executable, str(Path(__file__).resolve().parent / "agent.py"),
                                       "--config", str(config)]
        self.lock = threading.Lock()
        self.wrong_pins = 0
        self.locked_until = 0.0
        self.proc: Optional[subprocess.Popen] = None
        self.agent_starts = 0
        self.last_exit: Optional[int] = None
        self.paired_at: Optional[float] = None
        self.agent_started_at = 0.0
        self.restart_delay_s = 5.0  # first wait before restarting a stopped agent; doubles up to 60 s
        self.started_at = time.time()
        self._stop = threading.Event()

    # --- state ---------------------------------------------------------------------------------------------------
    def paired(self) -> bool:
        return bool(_read_yaml(self.config).get("api_key"))

    def server(self) -> str:
        return str(_read_yaml(self.config).get("backend_url") or self.default_server)

    def agent_running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def status(self) -> dict[str, Any]:
        return {"paired": self.paired(), "server": self.server(), "agent_running": self.agent_running(),
                "agent_starts": self.agent_starts, "last_agent_exit_code": self.last_exit,
                "pin_set": self._pin() is not None, "locked": time.time() < self.locked_until,
                "seconds_since_start": round(time.time() - self.started_at, 1),
                "seconds_to_pair": round(self.paired_at - self.started_at, 1) if self.paired_at else None}

    def _pin(self) -> Optional[str]:
        try:
            pin = self.pin_file.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return pin if len(pin) >= 6 else None

    # --- pairing -------------------------------------------------------------------------------------------------
    def pair(self, pin: str, code: str, server: str) -> tuple[bool, str]:
        with self.lock:
            if self.paired():
                return False, "This box is already paired."
            now = time.time()
            if now < self.locked_until:
                return False, f"Too many wrong PINs. Try again in {int(self.locked_until - now) // 60 + 1} minutes."
            expected = self._pin()
            if expected is None:
                return False, "This box has no setup PIN, so it cannot be paired. Reinstall it with the install script."
            if not hmac.compare_digest(pin.strip().encode(), expected.encode()):
                self.wrong_pins += 1
                if self.wrong_pins >= MAX_PIN_TRIES:
                    self.wrong_pins, self.locked_until = 0, now + LOCK_SECONDS
                    return False, "Wrong PIN. The form is locked for 10 minutes."
                return False, f"Wrong PIN. {MAX_PIN_TRIES - self.wrong_pins} tries left."
            self.wrong_pins = 0
            code = code.strip().upper().replace(" ", "").replace("-", "")
            if not CODE_RX.match(code):
                return False, "The pairing code is 6 letters and numbers, shown in the CamTrack app."
            server = (server or self.default_server).strip().rstrip("/")
            if not server:
                return False, "Type your CamTrack server address (ask whoever set up your CamTrack account)."
            scheme = urlsplit(server).scheme
            if scheme != "https" and not (self.allow_http and scheme == "http"):
                return False, "The server address must start with https://"
            from agent import pair_with_code  # noqa: WPS433 (the agent lives next to this file)

            try:
                pair_with_code(code, str(self.config), server=server)
            except SystemExit as exc:  # the agent reports pairing errors this way
                return False, str(exc).replace("Pairing failed: ", "The server said: ")
            except Exception as exc:  # network trouble
                return False, f"Could not reach the server ({type(exc).__name__}). Check the box's internet connection."
            self.paired_at = time.time()
        if self.run_agent:
            self.start_agent()
        return True, "Paired. The box is now connecting your cameras; add them in the CamTrack app."

    # --- agent supervisor ------------------------------------------------------------------------------------------
    def start_agent(self) -> None:
        if self.agent_running():
            return
        self.proc = subprocess.Popen(self.agent_cmd, cwd=str(Path(__file__).resolve().parent))
        self.agent_starts += 1
        self.agent_started_at = time.time()
        logger.info("Started the edge agent (pid %s)", self.proc.pid)

    def supervise(self, tick_s: float = 2.0) -> None:
        delay = self.restart_delay_s
        while not self._stop.wait(tick_s):
            if not self.run_agent or not self.paired():
                continue
            if self.proc is not None and self.proc.poll() is not None:
                self.last_exit = self.proc.returncode
                logger.warning("The edge agent stopped (exit %s); restarting in %.0f s", self.last_exit, delay)
                if self._stop.wait(delay):
                    break
                delay = min(60.0, delay * 2)
                self.proc = None
            if self.proc is None:
                self.start_agent()
            elif time.time() - self.agent_started_at > 120:  # ran steadily for 2 minutes: back to a short wait
                delay = self.restart_delay_s

    def stop(self) -> None:
        self._stop.set()
        if self.agent_running():
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _addresses() -> list[str]:
    out = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                out.add(ip)
    except OSError:
        pass
    return sorted(out)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>CamTrack Box</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#f8fafc;color:#0f172a;line-height:1.5}}
main{{max-width:28rem;margin:0 auto;padding:1.25rem}}h1{{font-size:1.4rem;margin:.5rem 0 1rem}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:1rem;margin-bottom:1rem}}
label{{display:block;font-weight:600;margin:.75rem 0 .25rem}}
input{{width:100%;box-sizing:border-box;font-size:1.1rem;padding:.7rem;border:1px solid #94a3b8;border-radius:8px}}
button{{margin-top:1rem;width:100%;min-height:48px;font-size:1rem;font-weight:700;color:#fff;background:#1d4ed8;border:0;border-radius:8px}}
.ok{{color:#15803d;font-weight:700}}.bad{{color:#b91c1c;font-weight:700}}.muted{{color:#475569;font-size:.9rem}}
</style></head><body><main>
<h1>CamTrack Box</h1>
{message}
<div class="card" data-testid="box-status">{status}</div>
{form}
<p class="muted">This page is only on your shop's network. It never shows camera passwords or the box's key.</p>
</main></body></html>"""


def render(box: Box, message: str = "", ok: bool = False) -> str:
    st = box.status()
    msg = f'<p class="{"ok" if ok else "bad"}" role="{"status" if ok else "alert"}" data-testid="box-message">{html.escape(message)}</p>' if message else ""
    lines = [f'<p class="{"ok" if st["paired"] else "bad"}">{"Paired with " + html.escape(st["server"]) if st["paired"] else "Not paired yet"}</p>']
    if st["paired"]:
        lines.append(f'<p>Camera software: <b>{"running" if st["agent_running"] else "starting"}</b></p>'
                     if box.run_agent else "<p>Camera software is run by another service.</p>")
        lines.append('<p class="muted">Add cameras in the CamTrack app: Cameras &amp; Sites, then Add camera.</p>')
    ips = _addresses()
    if ips:
        lines.append(f'<p class="muted">Box address: {html.escape(", ".join(ips))}</p>')
    form = ""
    if not st["paired"]:
        form = f"""<form class="card" method="post" action="/pair" autocomplete="off">
<p>In the CamTrack app: Cameras &amp; Sites, Add a box, Show pairing code.</p>
<label for="pin">Setup PIN (on the box label)</label><input id="pin" name="pin" inputmode="numeric" required>
<label for="code">Pairing code from the app</label><input id="code" name="code" maxlength="8" autocapitalize="characters" required>
<label for="server">CamTrack server</label><input id="server" name="server" value="{html.escape(st["server"])}" spellcheck="false">
<button type="submit">Pair this box</button></form>"""
    return PAGE.format(message=msg, status="".join(lines), form=form)


def make_handler(box: Box):
    class Handler(BaseHTTPRequestHandler):
        server_version = "CamTrackBox/1"

        def _send(self, code: int, body: bytes, ctype: str, extra: Optional[dict[str, str]] = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            path = urlsplit(self.path).path
            if path == "/status.json":
                self._send(200, json.dumps(box.status()).encode(), "application/json")
            elif path == "/":
                self._send(200, render(box).encode("utf-8"), "text/html; charset=utf-8")
            else:
                self._send(404, b"Not found", "text/plain")

        def do_POST(self):  # noqa: N802
            if urlsplit(self.path).path != "/pair":
                self._send(404, b"Not found", "text/plain")
                return
            length = min(int(self.headers.get("Content-Length") or 0), 4096)
            form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
            get = lambda k: (form.get(k) or [""])[0]  # noqa: E731
            ok, message = box.pair(get("pin"), get("code"), get("server"))
            self._send(200 if ok else 400, render(box, message, ok).encode("utf-8"), "text/html; charset=utf-8")

        def log_message(self, fmt: str, *args: Any) -> None:  # never log form bodies
            logger.info("%s %s", self.address_string(), fmt % args)

    return Handler


def serve(box: Box, host: str, port: int) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), make_handler(box))
    threading.Thread(target=httpd.serve_forever, daemon=True, name="box-http").start()
    threading.Thread(target=box.supervise, daemon=True, name="box-supervisor").start()
    if box.run_agent and box.paired():
        box.start_agent()
    return httpd


def main() -> None:
    p = argparse.ArgumentParser(description="CamTrack Box: first-boot pairing page and agent supervisor")
    p.add_argument("--config", required=True, help="Agent config.yaml (written when the box pairs)")
    p.add_argument("--pin-file", required=True, help="File with the setup PIN printed on the box label")
    p.add_argument("--server", default=os.getenv("CAMTRACK_SERVER", ""),
                   help="Your CamTrack server address, shown on the page (or set CAMTRACK_SERVER)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--run-agent", action="store_true", help="Run and restart the edge agent once paired")
    p.add_argument("--allow-http", action="store_true", help="Allow an http:// server (local testing only)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    box = Box(Path(args.config), Path(args.pin_file), args.server, args.run_agent, args.allow_http)
    httpd = serve(box, args.host, args.port)
    logger.info("CamTrack Box page on port %s (paired: %s)", args.port, box.paired())
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        box.stop()


if __name__ == "__main__":
    main()
