"""Phase 3 soak and fault test: a real edge agent, 4+ test cameras with recording on, and faults on a schedule.

What it measures, all from the running system:
* lost events, from the agent's delivery ledger (/api/accuracy/delivery): every event the agent numbered must be on
  the server, still queued on the agent, or refused (refusals are counted and listed too);
* recovery times after each fault: camera unplugged, camera rebooting, network/router outage, server restart,
  agent power loss;
* recording coverage, disk use against the cap (oldest-first eviction), and the agent's memory and CPU over time.

What is simulated, and so does not count as a real-world test:
* the cameras: the MediaMTX test relay looping a sample video (scripts/phase1/mediamtx_auth.yml);
* the events: the agent's timed "Test alert" (config test_events_every_seconds), sent through the same queue, clip
  and upload path as real alerts, because the sample video has no people in it. They are labelled as tests;
* the faults: a TCP relay that goes silent or refuses connections (faultproxy.py), killing the server process,
  and hard-killing the agent process. A real router restart and a real power cut still need the owner.

    python scripts/phase3/soak.py --duration 25m --plan quick        # short validation run
    python scripts/phase3/soak.py --duration 7d --plan daily         # the Phase 3 soak (PC awake and plugged in)
    python scripts/phase3/soak.py --summarize local/soak/<run>       # rebuild a run's summary

Output goes to local/soak/<run>/ (git-ignored): samples.jsonl, faults.jsonl, summary.json, summary.md and logs.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from faultproxy import FaultProxy  # noqa: E402

PY = str(ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))

# (minutes from start, fault, seconds the fault lasts)
QUICK_PLAN = [(4, "camera_unplug", 120), (8, "camera_reboot", 60), (12, "network_outage", 120),
              (17, "server_restart", 45), (21, "agent_power_loss", 60)]
DAILY_CYCLE = [("camera_unplug", 300), ("camera_reboot", 120), ("network_outage", 180),
               ("server_restart", 120), ("agent_power_loss", 300), (None, 0)]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_duration(text: str) -> float:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd])", text.strip())
    if not m:
        raise argparse.ArgumentTypeError("use e.g. 25m, 6h or 7d")
    return float(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def kill_tree(pid: int) -> None:
    """Hard kill a process and its children (a venv's python.exe starts the real interpreter as a child)."""
    import psutil

    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=10)


def keep_awake(on: bool) -> None:
    """Ask Windows not to sleep and to keep the screen on while the soak runs (undone at the end). On a Modern
    Standby laptop, turning the screen off is what starts standby, so the system flag alone did not stop a run being
    suspended (seen in soak quick2, on battery). Nothing can stop a closed lid or the user choosing Sleep."""
    if os.name != "nt":
        return
    es_continuous, es_system_required, es_display_required = 0x80000000, 0x00000001, 0x00000002
    flags = (es_system_required | es_display_required) if on else 0
    ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | flags)


def on_ac_power() -> Optional[bool]:
    """True on the charger, False on battery, None when the PC has no battery (a desktop)."""
    try:
        import psutil

        battery = psutil.sensors_battery()
    except Exception:
        return None
    return None if battery is None else bool(battery.power_plugged)


def wait_until(pred: Callable[[], bool], timeout: float, every: float = 1.0,
               since: Optional[float] = None) -> Optional[float]:
    """Seconds until pred() was true, or None if it never was within timeout. Counted from `since` (a time.time()
    value, such as the moment a fault ended) when given, so every recovery time has the same starting point."""
    t0 = time.time()
    start = t0 if since is None else since
    while time.time() - t0 <= timeout:
        try:
            if pred():
                return round(time.time() - start, 1)
        except Exception:
            pass
        time.sleep(every)
    return None


class Api:
    """The harness talks to the server directly (not through the agent's network), like an owner on mobile data."""

    def __init__(self, base: str, email: str, password: str) -> None:
        self.base, self.email, self.password, self.token = base, email, password, ""

    def login(self) -> None:
        r = requests.post(f"{self.base}/api/auth/login", json={"email": self.email, "password": self.password}, timeout=10)
        r.raise_for_status()
        self.token = r.json()["access_token"]

    def call(self, method: str, path: str, **kw: Any) -> Any:
        for attempt in range(2):
            r = requests.request(method, f"{self.base}{path}", headers={"Authorization": f"Bearer {self.token}"},
                                 timeout=kw.pop("timeout", 15), **kw)
            if r.status_code == 401 and attempt == 0:
                self.login()  # access tokens last 12 hours
                continue
            r.raise_for_status()
            return r.json() if r.content else None
        return None

    def get(self, path: str) -> Any:
        return self.call("GET", path)


class Soak:
    def __init__(self, args: argparse.Namespace, out: Path) -> None:
        self.args, self.out = args, out
        self.server_port, self.server_proxy_port = args.server_port, args.server_port + 1
        self.backend: Optional[subprocess.Popen] = None
        self.agent: Optional[subprocess.Popen] = None
        self.proxies: list[FaultProxy] = []
        self.server_proxy: Optional[FaultProxy] = None
        self.api: Optional[Api] = None
        self.state: dict[str, Any] = {}
        self.active_fault: Optional[str] = None
        self.stop = threading.Event()
        self._lock = threading.Lock()
        self._ps: dict[tuple[int, float], Any] = {}

    # -- processes -------------------------------------------------------------------------------------------
    def start_backend(self) -> None:
        log = open(self.out / "backend.log", "ab")
        self.backend = subprocess.Popen([PY, str(ROOT / "scripts" / "phase3" / "soak_backend.py"), "--data",
                                         str(self.out / "server"), "--port", str(self.server_port)],
                                        stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
        ok = wait_until(lambda: requests.get(f"http://127.0.0.1:{self.server_port}/api/health", timeout=2).ok, 90, 0.5)
        if ok is None:
            raise SystemExit("The soak backend did not start; see backend.log")

    def start_agent(self, pair_code: Optional[str] = None) -> None:
        log = open(self.out / "agent.log", "ab")
        cmd = [PY, str(ROOT / "edge-agent" / "agent.py"), "--config", str(self.out / "agent" / "config.yaml")]
        if pair_code:
            cmd += ["--pair", pair_code, "--server", f"http://127.0.0.1:{self.server_proxy_port}"]
        self.agent = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT / "edge-agent"),
                                      env={**os.environ, "PYTHONUNBUFFERED": "1"})

    # -- set up ----------------------------------------------------------------------------------------------
    def setup(self) -> None:
        a = self.args
        relay_host, relay_port = a.relay.rsplit(":", 1)
        base = 18600
        for i in range(a.cameras):
            self.proxies.append(FaultProxy(base + 1 + i, relay_host, int(relay_port), name=f"cam{i + 1}").start())
        self.server_proxy = FaultProxy(self.server_proxy_port, "127.0.0.1", self.server_port, name="server").start()
        self.start_backend()

        stamp = int(time.time())
        email, password = f"soak{stamp}@example.com", secrets.token_urlsafe(16)
        reg = requests.post(f"http://127.0.0.1:{self.server_port}/api/auth/register", timeout=15, json={
            "organization_name": f"Soak test {stamp}", "name": "Soak owner", "email": email, "password": password})
        reg.raise_for_status()
        self.api = Api(f"http://127.0.0.1:{self.server_port}", email, password)
        self.api.token = reg.json()["access_token"]
        self.api.call("POST", "/api/clearcam/retention-policy",
                      json={"retention_days": a.retention_days, "max_storage_gb": a.max_storage_gb})
        site = self.api.call("POST", "/api/sites", json={"name": "Soak site"})
        code = self.api.call("POST", f"/api/sites/{site['id']}/pairing-code", json={})["code"]

        agent_dir = self.out / "agent"
        agent_dir.mkdir(parents=True, exist_ok=True)
        (agent_dir / "config.yaml").write_text(json.dumps({
            "agent_name": "Soak PC",
            "queue_db_path": str(agent_dir / "edge_queue.db"),
            "test_events_every_seconds": a.test_event_every,
            "recording": {"dir": str(agent_dir / "recordings"), "fps": 5, "segment_seconds": 60, "max_width": 960,
                          "report_seconds": 30},
        }), encoding="utf-8")
        self.start_agent(pair_code=code)
        if wait_until(lambda: any(x["online"] for x in self.api.get("/api/edge-agents")["edge_agents"]), 120, 2) is None:
            raise SystemExit("The agent did not pair; see agent.log")
        agent_id = self.api.get("/api/edge-agents")["edge_agents"][0]["id"]

        user, pwd = os.environ.get("SOAK_CAM_USER", "camuser"), os.environ.get("SOAK_CAM_PASS", "C@m!pass#1")
        cams = []
        for i, proxy in enumerate(self.proxies):
            url = f"rtsp://{quote(user, safe='')}:{quote(pwd, safe='')}@127.0.0.1:{proxy.listen_port}/{a.relay_path}"
            cam = self.api.call("POST", "/api/cameras", json={"name": f"Soak camera {i + 1}", "rtsp_url": url,
                                                              "site_id": site["id"]})
            self.api.call("PUT", f"/api/cameras/{cam['id']}/recording", json={"enabled": True})
            cams.append(cam["id"])
        if wait_until(lambda: all(s == "online" for s in self.camera_statuses().values()), 180, 2) is None:
            raise SystemExit("Not every test camera came online; is the relay running? See agent.log")
        self.state = {"started_at": iso(utcnow()), "email": email, "password": password, "site_id": site["id"],
                      "agent_id": agent_id, "camera_ids": cams, "camera_ports": [p.listen_port for p in self.proxies],
                      "server_port": self.server_port, "plan": a.plan, "duration_s": a.duration,
                      "test_event_every_s": a.test_event_every, "max_storage_gb": a.max_storage_gb,
                      "retention_days": a.retention_days}
        self.save_state()

    def save_state(self) -> None:
        (self.out / "state.json").write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    # -- observations ----------------------------------------------------------------------------------------
    def camera_statuses(self) -> dict[int, str]:
        return {c["id"]: c["status"] for c in self.api.get("/api/cameras")["cameras"]}

    def agent_info(self) -> dict[str, Any]:
        return next(a for a in self.api.get("/api/edge-agents")["edge_agents"] if a["id"] == self.state["agent_id"])

    def delivery(self) -> dict[str, Any]:
        return next(a for a in self.api.get("/api/accuracy/delivery")["agents"] if a["agent_id"] == self.state["agent_id"])

    def agent_resources(self) -> dict[str, Any]:
        import psutil

        if not self.agent or self.agent.poll() is not None:
            return {}
        try:
            parent = psutil.Process(self.agent.pid)
            procs = []
            for p in [parent] + parent.children(recursive=True):
                # keep the same Process objects: cpu_percent() measures since the previous call on that object
                procs.append(self._ps.setdefault((p.pid, p.create_time()), p))
            rss = sum(p.memory_info().rss for p in procs)
            cpu = sum(p.cpu_percent(interval=None) for p in procs)
            return {"agent_rss_mb": round(rss / 1024 ** 2, 1), "agent_cpu_pct": round(cpu, 1)}
        except psutil.Error:
            return {}

    def rec_bytes(self) -> int:
        root = self.out / "agent" / "recordings"
        return sum(f.stat().st_size for f in root.rglob("*.webm") if f.is_file()) if root.exists() else 0

    def sample_loop(self) -> None:
        # Recording coverage of a finished window: (first check, every, window starts .. ends minutes ago).
        first, every, ago_start, ago_end = (6, 3, 5, 2) if self.args.plan == "quick" else (20, 15, 20, 5)
        next_cover = time.time() + first * 60
        while not self.stop.wait(self.args.sample_every):
            row: dict[str, Any] = {"t": iso(utcnow()), "fault": self.active_fault}
            try:
                row["cameras"] = self.camera_statuses()
                ag = self.agent_info()
                row.update({"agent_online": ag["online"], "agent_last_heartbeat": ag.get("last_heartbeat_at")})
                d = self.delivery()
                row["delivery"] = {k: d.get(k) for k in ("status", "last_seq", "received", "pending", "rejected", "lost",
                                                          "clips_dropped", "snapshots_dropped", "queue_bytes")}
            except Exception as exc:
                row["server_error"] = type(exc).__name__
            row.update(self.agent_resources())
            row["on_ac"] = on_ac_power()
            row["rec_bytes"] = self.rec_bytes()
            row["free_disk_gb"] = round(shutil.disk_usage(self.out).free / 1024 ** 3, 2)
            if time.time() >= next_cover:
                row["recording_cover"] = self.recording_cover(utcnow() - timedelta(minutes=ago_start),
                                                              utcnow() - timedelta(minutes=ago_end))
                next_cover += every * 60
            with self._lock, open(self.out / "samples.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")

    def recording_cover(self, start: datetime, end: datetime) -> dict[str, Any]:
        try:
            tl = self.api.get(f"/api/events/timeline?start={quote(iso(start))}&end={quote(iso(end))}")
        except Exception as exc:
            return {"error": type(exc).__name__}
        window = (end - start).total_seconds()
        out: dict[str, Any] = {"start": iso(start), "end": iso(end)}
        for cam in tl.get("cameras", []):
            covered = 0.0
            for r in (cam.get("recording") or {}).get("ranges") or []:
                a, b = max(parse_iso(r["start"]), start), min(parse_iso(r["end"]), end)
                covered += max(0.0, (b - a).total_seconds())
            out[str(cam["camera_id"])] = round(covered / window, 3)
        return out

    # -- faults ----------------------------------------------------------------------------------------------
    def drained_after(self, t: datetime, timeout: float = 900) -> Optional[float]:
        """Seconds until the agent reported (after t) nothing queued, every event accounted for."""
        def ok() -> bool:
            d = self.delivery()
            rep = parse_iso(d.get("reported_at"))
            return bool(rep and rep > t and d.get("pending") == 0)
        return wait_until(ok, timeout, 3, since=t.timestamp())

    def heartbeat_after(self, t: datetime, timeout: float = 600) -> Optional[float]:
        return wait_until(lambda: (parse_iso(self.agent_info().get("last_heartbeat_at")) or t) > t, timeout, 1,
                          since=t.timestamp())

    def all_online(self, since: datetime, timeout: float = 600) -> Optional[float]:
        return wait_until(lambda: all(s == "online" for s in self.camera_statuses().values()), timeout, 1,
                          since=since.timestamp())

    def run_fault(self, kind: str, seconds: int, index: int) -> dict[str, Any]:
        self.active_fault = kind
        res: dict[str, Any] = {"fault": kind, "planned_s": seconds, "at": iso(utcnow()),
                               "times_from": "fault start for *_saw_*; the end of the fault for recovery times"}
        before = self.delivery()
        try:
            if kind in ("camera_unplug", "camera_reboot"):
                i = index % len(self.proxies)
                cam_id = self.state["camera_ids"][i]
                res["camera_id"] = cam_id
                self.proxies[i].set_mode("blackhole" if kind == "camera_unplug" else "down")
                t0 = time.time()
                res["server_saw_offline_after_s"] = wait_until(lambda: self.camera_statuses()[cam_id] == "offline", seconds)
                time.sleep(max(0.0, seconds - (time.time() - t0)))
                self.proxies[i].set_mode("up")
                res["back_online_after_s"] = wait_until(lambda: self.camera_statuses()[cam_id] == "online", 600,
                                                        since=time.time())
                res["others_online"] = all(s == "online" for c, s in self.camera_statuses().items() if c != cam_id)
            elif kind == "network_outage":
                for p in self.proxies + [self.server_proxy]:
                    p.set_mode("blackhole")
                t0 = time.time()
                res["server_saw_agent_offline_after_s"] = wait_until(lambda: not self.agent_info()["online"], seconds)
                time.sleep(max(0.0, seconds - (time.time() - t0)))
                restored = utcnow()
                for p in self.proxies + [self.server_proxy]:
                    p.set_mode("up")
                res["heartbeat_after_s"] = self.heartbeat_after(restored)
                res["all_cameras_online_after_s"] = self.all_online(restored)
                res["queue_drained_after_s"] = self.drained_after(restored)
            elif kind == "server_restart":
                kill_tree(self.backend.pid)
                time.sleep(seconds)
                back = utcnow()  # recovery times include the server's own start-up
                self.start_backend()
                res["server_start_s"] = round(time.time() - back.timestamp(), 1)
                res["heartbeat_after_s"] = self.heartbeat_after(back)
                res["all_cameras_online_after_s"] = self.all_online(back)
                res["queue_drained_after_s"] = self.drained_after(back)
            elif kind == "agent_power_loss":
                kill_tree(self.agent.pid)
                t0 = time.time()
                res["server_saw_cameras_offline_after_s"] = wait_until(
                    lambda: all(s == "offline" for s in self.camera_statuses().values()), seconds)
                time.sleep(max(0.0, seconds - (time.time() - t0)))
                restarted = utcnow()
                self.start_agent()
                res["heartbeat_after_s"] = self.heartbeat_after(restarted)
                res["all_cameras_online_after_s"] = self.all_online(restarted)
                res["queue_drained_after_s"] = self.drained_after(restarted)
                rec_root = self.out / "agent" / "recordings"
                res["recording_resumed_after_s"] = wait_until(
                    lambda: any(f.stat().st_mtime > restarted.timestamp() for f in rec_root.rglob("*.webm")), 300, 1,
                    since=restarted.timestamp())
            d = self.delivery()
            res["lost_after"] = d.get("lost")
            res["rejected_after"] = d.get("rejected")
            res["new_lost"] = (d.get("lost") or 0) - (before.get("lost") or 0)
            res["new_rejected"] = (d.get("rejected") or 0) - (before.get("rejected") or 0)
        except Exception as exc:
            res["harness_error"] = f"{type(exc).__name__}: {exc}"
            for p in self.proxies + [self.server_proxy]:
                p.set_mode("up")
        finally:
            self.active_fault = None
        res["ended"] = iso(utcnow())
        with self._lock, open(self.out / "faults.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(res) + "\n")
        print(f"[soak] {kind}: {json.dumps({k: v for k, v in res.items() if k not in ('at', 'ended')})}", flush=True)
        return res

    def schedule(self) -> list[tuple[float, str, int]]:
        if self.args.plan == "quick":
            return [(m * 60, kind, secs) for m, kind, secs in QUICK_PLAN if m * 60 + secs < self.args.duration]
        if self.args.plan == "daily":
            plan, t, i = [], 3600.0, 0
            while t < self.args.duration - 3600:
                kind, secs = DAILY_CYCLE[i % len(DAILY_CYCLE)]
                if kind:
                    plan.append((t, kind, secs))
                t, i = t + 4 * 3600, i + 1
            return plan
        return []

    # -- run -------------------------------------------------------------------------------------------------
    def run(self) -> None:
        keep_awake(True)
        try:
            self.setup()
            print(f"[soak] running {self.args.duration / 3600:.2f} h with {len(self.proxies)} cameras; output in {self.out}",
                  flush=True)
            t_start = time.time()
            threading.Thread(target=self.sample_loop, daemon=True).start()
            for n, (at, kind, secs) in enumerate(self.schedule()):
                while time.time() - t_start < at:
                    time.sleep(1)
                self.run_fault(kind, secs, n)
            while time.time() - t_start < self.args.duration:
                time.sleep(5)
        except KeyboardInterrupt:
            print("[soak] stopped early by the operator", flush=True)
            self.state["stopped_early"] = True
        finally:
            for p in self.proxies + ([self.server_proxy] if self.server_proxy else []):
                p.set_mode("up")
            if self.api and self.state:
                ended = utcnow()
                self.state["ended_at"] = iso(ended)
                print("[soak] waiting for the agent to send everything it still holds…", flush=True)
                self.state["final_drain_s"] = self.drained_after(ended, timeout=900)
                try:
                    self.state["final_delivery"] = self.delivery()
                    self.state["final_cameras"] = self.camera_statuses()
                except Exception as exc:
                    self.state["final_error"] = type(exc).__name__
                self.save_state()
            self.stop.set()
            if self.agent and self.agent.poll() is None:
                kill_tree(self.agent.pid)
            if self.backend and self.backend.poll() is None:
                kill_tree(self.backend.pid)
            for p in self.proxies + ([self.server_proxy] if self.server_proxy else []):
                p.stop()
            keep_awake(False)
        if self.state:
            summarize(self.out)


# -- summary ---------------------------------------------------------------------------------------------------
def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def _stats(values: list[float]) -> dict[str, Any]:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return {"n": 0}
    pick = lambda q: vals[min(len(vals) - 1, int(round(q * (len(vals) - 1))))]  # noqa: E731
    return {"n": len(vals), "min": vals[0], "median": pick(0.5), "max": vals[-1]}


def summarize(out: Path) -> dict[str, Any]:
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    samples, faults = _read_jsonl(out / "samples.jsonl"), _read_jsonl(out / "faults.jsonl")
    started, ended = parse_iso(state["started_at"]), parse_iso(state.get("ended_at")) or utcnow()
    hours = (ended - started).total_seconds() / 3600
    d = state.get("final_delivery") or {}

    db_stats: dict[str, Any] = {}
    db_path = out / "server" / "soak.db"
    if db_path.exists():
        con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        try:
            q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
            db_stats = {
                "events": q("SELECT COUNT(*) FROM events"),
                "test_events": q("SELECT COUNT(*) FROM events WHERE type='test_alert'"),
                "other_events": q("SELECT COUNT(*) FROM events WHERE type!='test_alert'"),
                "events_without_clip": q("SELECT COUNT(*) FROM events WHERE type='test_alert' AND clip_path IS NULL"),
                "events_without_snapshot": q("SELECT COUNT(*) FROM events WHERE type='test_alert' AND snapshot_path IS NULL"),
                "clip_cut_off_by_shutdown": q("SELECT COUNT(*) FROM events WHERE meta_json LIKE '%clip_missing%'"),
                "duplicate_uids": q("SELECT COUNT(*) FROM (SELECT source_uid FROM events WHERE source_uid IS NOT NULL "
                                    "GROUP BY source_uid HAVING COUNT(*) > 1)"),
            }
        finally:
            con.close()

    cams = [str(c) for c in state.get("camera_ids", [])]
    quiet = [s for s in samples if not s.get("fault") and s.get("cameras")]
    online_share = {c: round(sum(1 for s in quiet if s["cameras"].get(c) == "online") / len(quiet), 4) if quiet else None
                    for c in cams}
    covers = [s["recording_cover"] for s in samples if isinstance(s.get("recording_cover"), dict) and "error" not in s["recording_cover"]]
    def stops_recording(f: dict[str, Any], cam: str) -> bool:
        """Faults that stop this camera's recording: its own unplug/reboot, a network outage (the camera relays go
        silent too) and the agent being killed. A server restart does not: recording is on the shop PC."""
        if f["fault"] in ("camera_unplug", "camera_reboot"):
            return str(f.get("camera_id")) == cam
        return f["fault"] in ("network_outage", "agent_power_loss")

    def overlaps_fault(c: dict[str, Any], cam: str) -> bool:
        a, b = parse_iso(c["start"]), parse_iso(c["end"])
        return any(stops_recording(f, cam) and parse_iso(f["at"]) < b and parse_iso(f.get("ended") or f["at"]) > a
                   for f in faults)

    rec = {}
    for c in cams:
        quiet_covers = [x[c] for x in covers if c in x and not overlaps_fault(x, c)]
        rec[c] = {"windows": sum(1 for x in covers if c in x), "quiet_windows": len(quiet_covers),
                  "mean_cover_quiet": round(sum(quiet_covers) / len(quiet_covers), 3) if quiet_covers else None,
                  "quiet_windows_below_90pct": sum(1 for v in quiet_covers if v < 0.9)}

    # The PC must stay awake and on the charger: a gap between samples means it slept or froze.
    times = [parse_iso(x["t"]) for x in samples if x.get("t")]
    steps = sorted((b - a).total_seconds() for a, b in zip(times, times[1:]))
    gap_limit = max(120.0, 4 * steps[len(steps) // 2]) if steps else 120.0
    gaps = [round(g, 1) for g in ((b - a).total_seconds() for a, b in zip(times, times[1:])) if g > gap_limit]
    power = [x.get("on_ac") for x in samples if x.get("on_ac") is not None]
    pc = {"sample_gaps_over_limit": len(gaps), "longest_gap_s": max(gaps) if gaps else 0.0, "gap_limit_s": gap_limit,
          "samples_on_battery": sum(1 for v in power if not v), "samples_with_power_known": len(power)}
    rss = [s["agent_rss_mb"] for s in samples if s.get("agent_rss_mb")]
    cpu = [s["agent_cpu_pct"] for s in samples if s.get("agent_cpu_pct") is not None]
    rec_bytes = [s["rec_bytes"] for s in samples if s.get("rec_bytes") is not None]
    cap = state.get("max_storage_gb", 0) * 1024 ** 3
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for f in faults:
        by_kind.setdefault(f["fault"], []).append(f)
    recovery = {}
    for kind, items in by_kind.items():
        keys = sorted({k for f in items for k, v in f.items() if k.endswith("_s") and k != "planned_s" and (v is None or isinstance(v, (int, float)))})
        recovery[kind] = {"count": len(items), **{k: _stats([f.get(k) for f in items]) for k in keys},
                          "never_recovered": sum(1 for f in items if any(f.get(k) is None for k in keys if "after" in k and "saw" not in k)),
                          "harness_errors": [f["harness_error"] for f in items if f.get("harness_error")]}

    lost = d.get("lost")
    summary = {
        "started_at": state["started_at"], "ended_at": iso(ended), "hours": round(hours, 2),
        "cameras": len(cams), "plan": state.get("plan"), "stopped_early": bool(state.get("stopped_early")),
        "delivery": {k: d.get(k) for k in ("status", "last_seq", "received", "received_after_report", "pending", "rejected",
                                           "lost", "lost_ranges", "clips_dropped", "snapshots_dropped")},
        "final_drain_s": state.get("final_drain_s"),
        "server_events": db_stats,
        "camera_online_share_outside_faults": online_share,
        "recording": rec,
        "recording_disk": {"cap_gb": state.get("max_storage_gb"), "max_gb": round(max(rec_bytes) / 1024 ** 3, 3) if rec_bytes else None,
                           "over_cap_by_more_than_15pct": bool(rec_bytes and cap and max(rec_bytes) > cap * 1.15)},
        "agent_memory_mb": {"first": rss[0] if rss else None, "last": rss[-1] if rss else None, "max": max(rss) if rss else None},
        "agent_cpu_pct_mean": round(sum(cpu) / len(cpu), 1) if cpu else None,
        "pc": pc,
        "faults": recovery,
        "gate": {
            "valid_7_day_soak": (hours >= 7 * 24 and len(cams) >= 4 and not state.get("stopped_early")
                                 and not gaps and not pc["samples_on_battery"]),
            "zero_lost_events": lost == 0 and (d.get("rejected") or 0) == 0 and d.get("pending") == 0,
            "recovery_times_measured": bool(faults),
        },
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(_markdown(summary), encoding="utf-8")
    print(_markdown(summary))
    return summary


def _markdown(s: dict[str, Any]) -> str:
    d = s["delivery"]
    lines = [
        f"# Soak run {s['started_at']} → {s['ended_at']} ({s['hours']} h, {s['cameras']} cameras, plan {s['plan']})",
        "",
        "Simulated: test cameras (relay looping a sample video), timed Test alert events, and the faults (see soak.py).",
        "",
        "## Events",
        f"- Agent numbered {d.get('last_seq')} events: {d.get('received')} on the server, {d.get('pending')} still queued, "
        f"{d.get('rejected')} refused, **{d.get('lost')} lost** (status {d.get('status')}).",
        f"- Clips dropped by the queue cap: {d.get('clips_dropped')}; snapshots dropped: {d.get('snapshots_dropped')}.",
        f"- Server: {s['server_events']}",
        f"- Final drain took {s['final_drain_s']} s.",
        "",
        "## Faults and recovery (seconds)",
    ]
    for kind, r in s["faults"].items():
        parts = [f"{k} {v.get('median')} (min {v.get('min')}, max {v.get('max')}, n {v.get('n')})"
                 for k, v in r.items() if isinstance(v, dict) and v.get("n")]
        lines.append(f"- **{kind}** ×{r['count']}: " + "; ".join(parts)
                     + (f"; never recovered {r['never_recovered']}" if r["never_recovered"] else "")
                     + (f"; harness errors {r['harness_errors']}" if r["harness_errors"] else ""))
    lines += [
        "",
        "## Cameras and recording",
        f"- Share of samples online outside faults: {s['camera_online_share_outside_faults']}",
        f"- Recording coverage outside faults: {s['recording']}",
        f"- Recording disk: max {s['recording_disk']['max_gb']} GB against a {s['recording_disk']['cap_gb']} GB cap"
        f" (over by >15%: {s['recording_disk']['over_cap_by_more_than_15pct']})",
        f"- Agent memory MB {s['agent_memory_mb']}, mean CPU {s['agent_cpu_pct_mean']}% of one core",
        "",
        "## The PC",
        f"- Pauses between samples longer than {s['pc']['gap_limit_s']:.0f} s (sleep or freeze): "
        f"{s['pc']['sample_gaps_over_limit']}, longest {s['pc']['longest_gap_s']} s",
        f"- Samples on battery: {s['pc']['samples_on_battery']} of {s['pc']['samples_with_power_known']} with power known",
        "",
        "## Gate",
        f"- Valid 7-day soak (≥7 days, ≥4 cameras, not stopped early, never asleep, on the charger): "
        f"{s['gate']['valid_7_day_soak']}",
        f"- 0 lost events (nothing lost, refused or left queued): {s['gate']['zero_lost_events']}",
        f"- Recovery times measured: {s['gate']['recovery_times_measured']}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duration", type=parse_duration, default=parse_duration("25m"))
    ap.add_argument("--plan", choices=("quick", "daily", "none"), default="quick")
    ap.add_argument("--cameras", type=int, default=4)
    ap.add_argument("--out", type=Path, help="run folder (default local/soak/<time>); must be git-ignored")
    ap.add_argument("--test-event-every", type=float, help="seconds between Test alerts per camera (quick 30, daily 300)")
    ap.add_argument("--max-storage-gb", type=float, default=1.0, help="recording cap (small, so eviction is exercised)")
    ap.add_argument("--retention-days", type=int, default=7)
    ap.add_argument("--relay", default="127.0.0.1:18554", help="the test camera relay")
    ap.add_argument("--relay-path", default="Streaming/Channels/101")
    ap.add_argument("--server-port", type=int, default=5060)
    ap.add_argument("--sample-every", type=float, default=30.0)
    ap.add_argument("--summarize", type=Path, help="only rebuild the summary of an existing run folder")
    args = ap.parse_args()
    if args.summarize:
        summarize(args.summarize)
        return
    if args.cameras < 1:
        raise SystemExit("--cameras must be at least 1")
    if args.test_event_every is None:
        args.test_event_every = 300.0 if args.plan == "daily" else 30.0
    out = (args.out or ROOT / "local" / "soak" / datetime.now().strftime("%Y%m%d-%H%M")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    ignored = subprocess.run(["git", "check-ignore", "-q", str(out)], cwd=str(ROOT)).returncode == 0
    if not ignored:
        raise SystemExit(f"{out} is not git-ignored; put soak runs under local/ so footage is never committed")
    if on_ac_power() is False:
        if args.duration >= 24 * 3600:
            raise SystemExit("This PC is on battery. Plug in the charger: a long soak must run on mains power "
                             "(on battery Windows suspends it).")
        print("[soak] warning: this PC is on battery; the run is marked so in the summary", flush=True)
    Soak(args, out).run()


if __name__ == "__main__":
    main()
