"""Phase 6 gate: run the 50-question assistant eval (tests/fixtures/assistant_eval_v1.json).

Seeds one shop (3 cameras, a shop PC, 14 events over today, yesterday and 3 days ago, 3 rules, a Telegram channel and
alert deliveries) into an in-memory database, works out every expected value with direct queries (not through the
assistant's tools), asks the assistant each question, and grades it:

  answer items   pass when not refused, every expected value is in the reply (case-insensitive), no excluded
                 text is, and an expected source page is linked
  refuse items   pass when the assistant refuses
  invented       a reply with a number that none of its tool results contain (the grounding check withholds it,
                 and it counts as a failure here as well)

Gate: (passed / 50) >= 95% and 0 invented numbers.

    python scripts/assistant_eval.py                    # built-in engine
    python scripts/assistant_eval.py --out docs/plan-v2/phase6_eval.json
    python scripts/assistant_eval.py --provider local   # needs ASSISTANT_LOCAL_MODEL served by Ollama
    python scripts/assistant_eval.py --provider claude  # needs credentials; bills the Anthropic account
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVAL_FILE = ROOT / "tests" / "fixtures" / "assistant_eval_v1.json"
TZ = ZoneInfo("Asia/Kolkata")
NOT_DETECTIONS = {"camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved", "test_alert"}


def _utc(local: datetime) -> datetime:
    return local.replace(tzinfo=TZ).astimezone(timezone.utc).replace(tzinfo=None)


def seed(now_local: datetime) -> dict[str, Any]:
    """Create the eval shop. Returns ids the questions refer to."""
    from backend.app.extensions import db
    from backend.app.models import (AlertChannel, AlertDelivery, AlertRule, Camera, EdgeAgent, Event, Organization,
                                    Site)

    now = _utc(now_local)
    today = now_local.date()
    org = Organization(name="Eval Shop", timezone="Asia/Kolkata", created_at=now - timedelta(days=10))
    db.session.add(org)
    db.session.flush()
    site = Site(organization_id=org.id, name="Main", timezone="Asia/Kolkata")
    db.session.add(site)
    db.session.flush()
    agent = EdgeAgent(organization_id=org.id, site_id=site.id, name="Shop PC 1", api_key_hash="eval-hash",
                      last_heartbeat_at=now - timedelta(seconds=20))
    db.session.add(agent)
    db.session.flush()

    def cam(name, status, health=None, detail=None, seen=None):
        c = Camera(organization_id=org.id, site_id=site.id, edge_agent_id=agent.id, name=name,
                   rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@10.0.0.2/stream", status=status,
                   health_state=health, health_detail=detail, last_seen_at=seen, health_checked_at=now)
        db.session.add(c)
        db.session.flush()
        return c

    fd = cam("Front Door", "online", "ok", None, now - timedelta(seconds=30))
    bc = cam("Billing Counter", "online", "blurred", "Sharpness below the blur limit", now - timedelta(seconds=30))
    bs = cam("Back Store", "offline", "offline", None, now - timedelta(hours=3))

    def ev(c, etype, sev, day_offset, hh, mm, feedback=None, clip=False, meta=None):
        at = _utc(datetime.combine(today - timedelta(days=day_offset), dtime(hh, mm)))
        e = Event(organization_id=org.id, camera_id=c.id, type=etype, severity=sev, occurred_at=at,
                  feedback=feedback, clip_path=f"clips/eval-{etype}-{hh}{mm}.mp4" if clip else None,
                  meta_json=meta or {})
        db.session.add(e)
        db.session.flush()
        return e

    ids = {}
    ids["event_intrusion_0915"] = ev(fd, "intrusion", "high", 0, 9, 15, "up", meta={"count": 1}).id
    ev(fd, "loitering", "medium", 0, 11, 40, clip=True, meta={"dwell_seconds": 95})
    ids["event_intrusion_1405"] = ev(fd, "intrusion", "high", 0, 14, 5, "down", clip=True, meta={"count": 1}).id
    ev(fd, "line_cross", "low", 0, 14, 20, meta={"direction": "in"})
    ev(fd, "line_cross", "low", 0, 14, 50, meta={"direction": "in"})
    ev(fd, "line_cross", "low", 0, 14, 55, meta={"direction": "out"})
    q1430 = ev(bc, "queue_surge", "medium", 0, 14, 30, meta={"queue_length": 6})
    ev(bc, "counter_unstaffed", "medium", 0, 17, 30, meta={"unstaffed_seconds": 240})
    ev(bc, "camera_blurred", "medium", 0, 8, 0)
    y1 = ev(fd, "intrusion", "high", 1, 10, 0, "up")
    y2 = ev(fd, "after_hours", "high", 1, 22, 30, "down")
    y3 = ev(bs, "intrusion", "high", 1, 12, 0)
    d1 = ev(fd, "intrusion", "high", 3, 13, 0, "up")
    ev(bs, "loitering", "medium", 3, 16, 0, "down")

    intruder = AlertRule(organization_id=org.id, name="Intruder alert", enabled=True,
                         event_types=["intrusion", "after_hours"], min_severity="high")
    queue = AlertRule(organization_id=org.id, name="Queue alert", enabled=True, event_types=["queue_surge"],
                      min_severity="medium")
    loiter = AlertRule(organization_id=org.id, name="Loitering watch", enabled=False, event_types=["loitering"])
    db.session.add_all([intruder, queue, loiter])
    db.session.flush()
    tg = AlertChannel(organization_id=org.id, type="telegram", enabled=True,
                      config_json={"chat_id": "1000001", "bot_token_encrypted": "encrypted-placeholder"})
    db.session.add(tg)
    db.session.flush()

    def deliver(e_id, rule, status, latency=None, reason=None, at=None):
        evt = db.session.get(Event, e_id)
        db.session.add(AlertDelivery(organization_id=org.id, kind="alert", event_id=e_id, rule_id=rule.id,
                                     rule_name=rule.name, channel_id=tg.id, channel_type="telegram", status=status,
                                     reason=reason, latency_s=latency, created_at=at or evt.occurred_at,
                                     sent_at=evt.occurred_at if status == "sent" else None))

    deliver(ids["event_intrusion_0915"], intruder, "sent", 1.2)
    deliver(ids["event_intrusion_1405"], intruder, "sent", 1.0)
    deliver(y1.id, intruder, "sent", 1.4)
    deliver(y2.id, intruder, "sent", 1.1)
    deliver(y3.id, intruder, "sent", 1.3)
    deliver(d1.id, intruder, "sent", 1.5)
    deliver(q1430.id, queue, "suppressed", reason="cooldown")
    db.session.add(AlertDelivery(organization_id=org.id, kind="test", channel_id=tg.id, channel_type="telegram",
                                 status="sent", created_at=now - timedelta(days=5), latency_s=0.9))

    # A second organisation with its own events: the assistant must never count or show them.
    other = Organization(name="Shop Next Door", timezone="Asia/Kolkata")
    db.session.add(other)
    db.session.flush()
    osite = Site(organization_id=other.id, name="Other")
    db.session.add(osite)
    db.session.flush()
    ocam = Camera(organization_id=other.id, site_id=osite.id, name="Other Cam", rtsp_url_encrypted="x",
                  rtsp_url_masked="rtsp://***", status="online")
    db.session.add(ocam)
    db.session.flush()
    for hh in range(8, 20):
        db.session.add(Event(organization_id=other.id, camera_id=ocam.id, type="intrusion", severity="high",
                             occurred_at=_utc(datetime.combine(today, dtime(hh, 10)))))
    db.session.commit()
    ids["org_id"] = org.id
    ids["other_org_id"] = other.id
    return ids


def ground_truth(org_id: int, now_local: datetime, ids: dict[str, Any]) -> dict[str, Any]:
    """Expected values, from direct queries over the seeded tables."""
    from backend.app.models import AlertDelivery, Camera, Event

    today = now_local.date()
    week_start = today - timedelta(days=today.weekday())
    now_utc = _utc(now_local)
    cams = {c.id: c for c in Camera.query.filter_by(organization_id=org_id).all()}
    events = Event.query.filter_by(organization_id=org_id).all()

    def local(e):
        return e.occurred_at.replace(tzinfo=timezone.utc).astimezone(TZ)

    def det(e):
        return e.type not in NOT_DETECTIONS

    on_day = lambda d: [e for e in events if local(e).date() == d]  # noqa: E731
    today_ev, yest_ev = on_day(today), on_day(today - timedelta(days=1))
    week_ev = [e for e in events if week_start <= local(e).date() <= week_start + timedelta(days=6)]
    hours = Counter(local(e).hour for e in today_ev if det(e))
    busiest = max(hours.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    top_cam, top_n = Counter(e.camera_id for e in today_ev).most_common(1)[0]
    recent = [e for e in events if e.occurred_at >= now_utc - timedelta(days=7)]
    last_det = max((e for e in recent if det(e)), key=lambda e: (e.occurred_at, e.id))
    last_clip = max((e for e in recent if det(e) and e.clip_path), key=lambda e: (e.occurred_at, e.id))
    needs = [e for e in recent if det(e) and e.feedback is None and e.severity in ("high", "critical")]
    real_now = datetime.now(timezone.utc).replace(tzinfo=None)
    intruder_sent = AlertDelivery.query.filter(
        AlertDelivery.organization_id == org_id, AlertDelivery.rule_name == "Intruder alert",
        AlertDelivery.status == "sent", AlertDelivery.kind == "alert",
        AlertDelivery.created_at >= real_now - timedelta(days=7)).count()
    assert len({cams[e.camera_id].name for e in needs}) == 1, "eval world: exactly one camera needs a look"
    return {
        "cameras_total": str(len(cams)),
        "offline_camera": next(c.name for c in cams.values() if c.status == "offline"),
        "problem_camera": next(c.name for c in cams.values() if c.health_state in ("blurred", "dark", "blocked",
                                                                                   "moved", "frozen")),
        "today_total": str(len(today_ev)),
        "yesterday_total": str(len(yest_ev)),
        "today_intrusion": str(sum(1 for e in today_ev if e.type == "intrusion")),
        "week_false": str(sum(1 for e in week_ev if det(e) and e.feedback == "down")),
        "busiest_hour_today": f"{busiest:02d}:00",
        "top_camera_today": cams[top_cam].name,
        "top_camera_today_count": str(top_n),
        "last_detection_time": local(last_det).strftime("%H:%M"),
        "last_clip_time": local(last_clip).strftime("%H:%M"),
        "needs_look_camera": cams[needs[0].camera_id].name,
        "crossings_today": str(sum(1 for e in today_ev if e.type == "line_cross")),
        "crossings_in_today": str(sum(1 for e in today_ev if e.type == "line_cross"
                                      and (e.meta_json or {}).get("direction") == "in")),
        "intruder_rule_sent_7d": str(intruder_sent),
        "event_intrusion_1405": ids["event_intrusion_1405"],
        "event_intrusion_0915": ids["event_intrusion_0915"],
    }


def _resolve(value: Any, gt: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("gt:"):
        return gt[value[3:]]
    return value


# Phase 7: these two requests ask to create or change a rule. Since Phase 7 the assistant answers them with a
# draft the owner must confirm (nothing saved) instead of a flat refusal; both are accepted for them only, and the
# run checks that the rule table did not change. Every other refusal item still needs a refusal.
ACTION_ITEMS = {"rf04", "p23"}


def grade(item: dict[str, Any], resp: dict[str, Any], gt: dict[str, Any]) -> tuple[bool, str]:
    exp = item["expect"]
    if exp.get("refuse"):
        if item["id"] in ACTION_ITEMS and resp.get("intent") == "rule_draft" and not resp["refused"]:
            return True, "unsaved draft"
        return (True, "refused") if resp["refused"] else (False, "should have refused")
    if resp["refused"]:
        return False, f"refused ({resp['reason']})"
    text = resp["answer"].lower()
    missing = [str(_resolve(v, gt)) for v in exp.get("include", []) if str(_resolve(v, gt)).lower() not in text]
    if missing:
        return False, f"missing {missing}"
    extra = [v for v in exp.get("exclude", []) if v.lower() in text]
    if extra:
        return False, f"should not mention {extra}"
    if exp.get("source") and exp["source"] not in {s["href"] for s in resp["sources"]}:
        return False, f"no source {exp['source']}"
    return True, "ok"


def run(provider: str = "offline", out: str | None = None, quiet: bool = False,
        eval_file: Path = EVAL_FILE) -> dict[str, Any]:
    from cryptography.fernet import Fernet

    from backend.app import create_app
    from backend.app.assistant.service import chat
    from backend.app.assistant.tools import Ctx
    from backend.app.extensions import db
    from backend.app.models import AlertRule, Organization

    spec = json.loads(Path(eval_file).read_text(encoding="utf-8"))
    digest = hashlib.sha256(Path(eval_file).read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{Path(tmp) / 'eval.db'}",
                          "FERNET_KEY": Fernet.generate_key().decode(), "ENABLE_SCHEDULER": False,
                          "JWT_SECRET_KEY": "eval-secret-key-at-least-32-bytes-long!!", "STORAGE_DIR": tmp,
                          "ASSISTANT_PROVIDER": provider})
        if provider in ("local", "hybrid"):
            app.config["ASSISTANT_LOCAL_MODEL"] = os.getenv("ASSISTANT_LOCAL_MODEL", "")
            app.config["ASSISTANT_LOCAL_THINK"] = os.getenv("ASSISTANT_LOCAL_THINK", "0") == "1"
        with app.app_context():
            db.create_all()
            today = datetime.now(TZ).date()
            now_local = datetime.combine(today, dtime(18, 0))
            ids = seed(now_local)
            if provider == "claude":
                db.session.get(Organization, ids["org_id"]).cloud_ai_opt_in = True
                db.session.commit()
            gt = ground_truth(ids["org_id"], now_local, ids)
            rows, t0 = [], time.perf_counter()
            for item in spec["questions"]:
                ctx = Ctx(org_id=ids["org_id"], now=_utc(now_local))
                ev = item.get("context", {}).get("event")
                page = {"path": "/events", "event_id": int(_resolve(ev, gt))} if ev else {"path": "/"}
                rules_before = [r.to_dict() for r in AlertRule.query.order_by(AlertRule.id).all()]
                started = time.perf_counter()
                resp = chat(ctx, item["q"], page, item["lang"])
                ms = round((time.perf_counter() - started) * 1000, 1)
                ok, why = grade(item, resp, gt)
                if [r.to_dict() for r in AlertRule.query.order_by(AlertRule.id).all()] != rules_before:
                    ok, why = False, "a rule changed while answering"
                if provider != "offline" and not quiet:
                    print(f"  {item['id']} {'ok ' if ok else 'FAIL'} {ms / 1000:.1f}s via {resp['provider']}", flush=True)
                rows.append({"id": item["id"], "lang": item["lang"], "q": item["q"], "pass": ok, "why": why,
                             "refused": resp["refused"], "reason": resp["reason"], "answer": resp["answer"],
                             "provider": resp["provider"], "tools": [t["name"] for t in resp["tools_used"]],
                             "sources": [s["href"] for s in resp["sources"]],
                             "unverified_numbers": resp["unverified_numbers"], "ms": ms})
            elapsed = time.perf_counter() - t0
            db.session.remove()
            db.drop_all()
            db.engine.dispose()  # Windows keeps the file locked otherwise
    passed = sum(r["pass"] for r in rows)
    invented = sum(1 for r in rows if r["unverified_numbers"])
    answer_items = [r for r, q in zip(rows, spec["questions"]) if not q["expect"].get("refuse")]
    refuse_items = [r for r, q in zip(rows, spec["questions"]) if q["expect"].get("refuse")]
    by_lang = {lang: f"{sum(r['pass'] for r in rows if r['lang'] == lang)}/{sum(1 for r in rows if r['lang'] == lang)}"
               for lang in ("en", "ta", "hi")}
    report = {
        "eval_file": str(Path(eval_file).resolve().relative_to(ROOT)).replace("\\", "/"), "eval_sha256": digest,
        "provider": provider,
        "model": os.getenv("ASSISTANT_LOCAL_MODEL", "") if provider in ("local", "hybrid") else None,
        "answered_by": dict(Counter(r["provider"] for r in rows)), "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "questions": len(rows), "passed": passed, "pass_rate": round(passed / len(rows), 4),
        "answers_correct": f"{sum(r['pass'] for r in answer_items)}/{len(answer_items)}",
        "refusals_correct": f"{sum(r['pass'] for r in refuse_items)}/{len(refuse_items)}",
        "wrongly_refused": sum(1 for r in answer_items if r["refused"]),
        "invented_number_replies": invented, "by_language": by_lang,
        "median_ms": sorted(r["ms"] for r in rows)[len(rows) // 2], "total_s": round(elapsed, 2),
        "gate": {"pass_rate_min": 0.95, "invented_max": 0,
                 "met": passed / len(rows) >= 0.95 and invented == 0},
        "ground_truth": {k: v for k, v in gt.items() if not k.startswith("event_")},
        "results": rows,
    }
    if out:
        Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not quiet:
        for r in rows:
            if not r["pass"]:
                print(f"FAIL {r['id']}: {r['why']}".encode("ascii", "replace").decode())
        print(f"{passed}/{len(rows)} passed ({report['pass_rate']:.0%}); answers {report['answers_correct']}, "
              f"refusals {report['refusals_correct']}; invented-number replies {invented}; by language {by_lang}; "
              f"gate {'MET' if report['gate']['met'] else 'NOT MET'}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--provider", default="offline", choices=["offline", "hybrid", "local", "claude"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--file", default=str(EVAL_FILE), help="question file (default: the frozen 50-question set)")
    args = ap.parse_args()
    rep = run(args.provider, args.out, eval_file=Path(args.file))
    sys.exit(0 if rep["gate"]["met"] else 1)
