"""Phase 7 gate: plain-language requests -> intended rules, and no notification without a matching rule.

Part 1 drafts each request in tests/fixtures/rule_requests_v1.json (frozen before the drafter was written) on a
seeded shop and compares the draft with the intended rule, field by field. Nothing is saved while drafting; the
script checks the rule table is unchanged after every request.

Part 2 saves every drafted new rule as an owner would (drawing the missing zones), replays a week of synthetic
events through the real alert engine, sends with a fake channel, and audits every alert that was queued or sent:
its rule must exist, be on, match the event (kind, camera, zone, severity, measured value), allow the event's time,
reach its count, and allow the channel; quiet hours must have held back what they should. Then it undoes the
saved rules and replays again: an undone rule must send nothing.

    python scripts/rule_eval.py                       # built-in parser
    python scripts/rule_eval.py --mode local          # local model (ASSISTANT_LOCAL_MODEL, Ollama)
    python scripts/rule_eval.py --mode hybrid         # built-in, model when the built-in parser can't
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import tempfile
import time
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVAL_FILE = ROOT / "tests" / "fixtures" / "rule_requests_v1.json"
TZ = ZoneInfo("Asia/Kolkata")
SQUARE = [{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.2, "y": 0.8}]


def _utc(local: datetime) -> datetime:
    return local.replace(tzinfo=TZ).astimezone(timezone.utc).replace(tzinfo=None)


def seed() -> dict[str, Any]:
    from backend.app.extensions import db
    from backend.app.models import AlertChannel, AlertRule, Camera, EdgeAgent, Organization, Site, Zone

    org = Organization(name="Rule Eval Shop", timezone="Asia/Kolkata", quiet_hours_start=23, quiet_hours_end=7,
                       opening_hours={"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "21:00"})
    db.session.add(org)
    db.session.flush()
    site = Site(organization_id=org.id, name="Main", timezone="Asia/Kolkata")
    db.session.add(site)
    db.session.flush()
    agent = EdgeAgent(organization_id=org.id, site_id=site.id, name="Shop PC", api_key_hash="h")
    db.session.add(agent)
    db.session.flush()
    cams, zones = {}, {}
    layout = {"Front Door": [("Entrance line", "line"), ("Doorway", "intrusion")],
              "Billing Counter": [("Counter", "counter"), ("Queue", "queue")],
              "Back Store": [("Store room", "intrusion")], "Gate": [("Gate", "gate")], "Parking": []}
    for name, zl in layout.items():
        c = Camera(organization_id=org.id, site_id=site.id, edge_agent_id=agent.id, name=name, rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@10.0.0.2/s",
                   status="online")
        db.session.add(c)
        db.session.flush()
        cams[name] = c
        for zname, ztype in zl:
            z = Zone(organization_id=org.id, camera_id=c.id, name=zname, type=ztype, polygon_json=SQUARE)
            db.session.add(z)
            db.session.flush()
            zones[zname] = z
    tg = AlertChannel(organization_id=org.id, type="telegram", enabled=True, min_severity="low",
                      config_json={"chat_id": "1000001", "bot_token_encrypted": "placeholder"})
    em = AlertChannel(organization_id=org.id, type="email", enabled=True, min_severity="high",
                      config_json={"to": ["owner@example.com"]})
    db.session.add_all([tg, em])
    db.session.flush()
    from backend.app import alerts as alert_engine

    alert_engine.ensure_default_rule(org.id)
    db.session.add_all([
        AlertRule(organization_id=org.id, name="Intruder alert", event_types=["intrusion"], min_severity="high",
                  camera_ids=[], zone_ids=[], schedule_json={}, channel_ids=[], cooldown_seconds=300),
        AlertRule(organization_id=org.id, name="Queue alert", event_types=["queue_surge"], min_severity="low",
                  camera_ids=[cams["Billing Counter"].id], zone_ids=[], schedule_json={}, field="queue_length",
                  field_min=5, channel_ids=[], cooldown_seconds=300),
        AlertRule(organization_id=org.id, name="Loitering watch", event_types=["loitering"], enabled=False,
                  min_severity="low", camera_ids=[], zone_ids=[], schedule_json={}, channel_ids=[])])
    db.session.commit()
    return {"org_id": org.id, "cams": {k: v.id for k, v in cams.items()}, "zones": {k: v.id for k, v in zones.items()},
            "channels": {"telegram": tg.id, "email": em.id}}


def _effective_zones(rule: dict[str, Any], ids: dict[str, Any]) -> set[str]:
    from backend.app.assistant.rule_draft import ZONE_TYPES
    from backend.app.models import Zone

    zname = {v: k for k, v in ids["zones"].items()}
    if rule["zone_ids"]:
        return {zname.get(z, f"zone {z}") for z in rule["zone_ids"]}
    needs = ZONE_TYPES.get(rule["event_types"][0], ())
    q = Zone.query.filter(Zone.organization_id == ids["org_id"], Zone.type.in_(needs or ("-",)))
    if rule["camera_ids"]:
        q = q.filter(Zone.camera_id.in_(rule["camera_ids"]))
    return {z.name for z in q.all()}


def _sched(s: dict[str, Any]) -> dict[str, Any]:
    if not s:
        return {}
    days = sorted(s.get("days") or [])
    return {"days": [] if len(days) == 7 else days, "start": s.get("start"), "end": s.get("end")}


def grade(item: dict[str, Any], d: dict[str, Any], ids: dict[str, Any]) -> tuple[bool, list[str]]:
    exp = item["expect"]
    cam_name = {v: k for k, v in ids["cams"].items()}
    ch_type = {v: k for k, v in ids["channels"].items()}
    errs: list[str] = []
    if d["action"] != exp["action"]:
        return False, [f"action {d['action']} (reason {d.get('reason') or d.get('missing')}) != {exp['action']}"]
    if exp["action"] == "refuse":
        return (d.get("reason") == exp["reason"]), ([] if d.get("reason") == exp["reason"] else
                                                    [f"reason {d.get('reason')}"])
    if exp["action"] == "clarify":
        return (d.get("missing") == exp["missing"]), ([] if d.get("missing") == exp["missing"] else
                                                      [f"missing {d.get('missing')}"])
    if exp["action"] in ("update", "delete"):
        if (d.get("target") or {}).get("name") != exp["rule"]:
            errs.append(f"rule {(d.get('target') or {}).get('name')}")
        if exp["action"] == "update":
            got = dict(d.get("changes") or {})
            if "schedule" in got:
                got["schedule"] = _sched(got["schedule"])
            want = {k: (_sched(v) if k == "schedule" else v) for k, v in exp["changes"].items()}
            if got != want:
                errs.append(f"changes {got} != {want}")
        return not errs, errs
    r = d["rule"]
    if sorted(r["event_types"]) != sorted(exp["event_types"]):
        errs.append(f"kinds {r['event_types']}")
    if "cameras" in exp and sorted(cam_name.get(c, c) for c in r["camera_ids"]) != sorted(exp["cameras"]):
        errs.append(f"cameras {[cam_name.get(c, c) for c in r['camera_ids']]}")
    if "zones" in exp and _effective_zones(r, ids) != set(exp["zones"]):
        errs.append(f"zones {sorted(_effective_zones(r, ids))}")
    if "zone_needed" in exp:
        zn = d.get("zone_needed") or {}
        if zn.get("camera") != exp["zone_needed"]["camera"] or zn.get("type") != exp["zone_needed"]["type"]:
            errs.append(f"zone_needed {zn}")
    elif d.get("zone_needed"):
        errs.append(f"unexpected zone_needed {d['zone_needed']}")
    if _sched(r["schedule"]) != _sched(exp.get("schedule", {})):
        errs.append(f"schedule {r['schedule']}")
    if r["field"] != exp.get("field") or (exp.get("field") and r["field_min"] != exp.get("field_min")):
        errs.append(f"field {r['field']} {r['field_min']}")
    if (r["min_count"], r["window_minutes"] if r["min_count"] > 1 else None) != (
            exp.get("min_count", 1), exp.get("window_minutes")):
        errs.append(f"count {r['min_count']}/{r['window_minutes']}")
    if r["min_severity"] != exp.get("min_severity", "low"):
        errs.append(f"severity {r['min_severity']}")
    chans = sorted(ch_type.get(c, c) for c in r["channel_ids"]) or ["all"]
    if chans != sorted(exp.get("channels", ["all"])):
        errs.append(f"channels {chans}")
    if r["send_in_quiet_hours"] != exp.get("send_in_quiet_hours", False):
        errs.append(f"quiet {r['send_in_quiet_hours']}")
    if "cooldown_seconds" in exp and r["cooldown_seconds"] != exp["cooldown_seconds"]:
        errs.append(f"cooldown {r['cooldown_seconds']}")
    if exp.get("warning") and exp["warning"] not in {w["code"] for w in d["warnings"]}:
        errs.append(f"no {exp['warning']} warning")
    return not errs, errs


def _rule_table() -> list[str]:
    from backend.app.models import AlertRule, Zone

    return [json.dumps(r.to_dict(), sort_keys=True, default=str) for r in AlertRule.query.order_by(AlertRule.id)
            ] + [f"zones={Zone.query.count()}"]


def replay_audit(ids: dict[str, Any], start_local: datetime, days: int = 7, per_day: int = 120, seed_n: int = 7
                 ) -> dict[str, Any]:
    """Synthetic events through the real engine; audit each queued/sent alert against its rule."""
    from backend.app import alerts as alert_engine
    from backend.app import channels
    from backend.app.extensions import db
    from backend.app.models import AlertDelivery, AlertRule, Event, Organization, Zone

    rnd = random.Random(seed_n)
    org = db.session.get(Organization, ids["org_id"])
    zones = Zone.query.filter_by(organization_id=ids["org_id"]).all()
    kinds_for_zone = {"intrusion": ["intrusion"], "line": ["line_cross"], "counter": ["counter_unstaffed"],
                      "queue": ["queue_surge", "queue_walkaway"], "gate": ["vehicle_gate_entry", "vehicle_gate_dwell"],
                      "dwell": ["loitering"]}
    field_for = {"counter_unstaffed": ("unstaffed_seconds", 60, 900), "loitering": ("dwell_seconds", 30, 600),
                 "vehicle_gate_dwell": ("dwell_seconds", 60, 1200), "queue_surge": ("queue_length", 3, 12),
                 "line_cross": ("hourly_count", 1, 90), "intrusion": ("count", 1, 4)}
    from backend.app.metric_catalogue import metric
    sources = [(z.camera_id, z.id, k) for z in zones for k in kinds_for_zone.get(z.type, [])]
    sources += [(cid, None, k) for cid in ids["cams"].values()
                for k in ("camera_dark_blocked", "camera_blurred", "camera_moved", "fire_smoke_experimental")]
    sent_log: list[int] = []

    def fake_sender(row: AlertDelivery, msg: Any) -> Any:
        sent_log.append(row.id)
        return channels.SendResult(True, ref=f"fake-{row.id}")

    first_id = (db.session.query(db.func.max(AlertDelivery.id)).scalar() or 0)
    events = 0
    for day in range(days):
        for _ in range(per_day):
            cid, zid, kind = rnd.choice(sources)
            at_local = datetime.combine(start_local.date() + timedelta(days=day), dtime(0, 0)) + timedelta(
                seconds=rnd.randrange(86400))
            meta: dict[str, Any] = {"zone_id": zid} if zid else {}
            if kind in field_for:
                f, lo, hi = field_for[kind]
                meta[f] = rnd.randint(lo, hi)
            sev = (metric(kind) or {}).get("default_severity", "medium")
            if rnd.random() < 0.1:
                sev = rnd.choice(["low", "medium", "high", "critical"])
            e = Event(organization_id=ids["org_id"], camera_id=cid, type=kind, severity=sev,
                      occurred_at=_utc(at_local), meta_json=meta)
            db.session.add(e)
            db.session.flush()
            alert_engine.evaluate_event(e, now=e.occurred_at + timedelta(seconds=2))
            db.session.commit()
            events += 1
    while alert_engine.dispatch_pending(limit=500, now=datetime.utcnow() + timedelta(days=30),
                                        sender=fake_sender):
        pass

    rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}

    def mins(v: str) -> int:
        h, m = v.split(":")
        return int(h) * 60 + int(m)

    def independent(rule: AlertRule, evt: Event) -> str | None:
        """The rule's meaning, checked without the engine's own matching code."""
        types, meta = rule.event_types or [], evt.meta_json or {}
        if "*" not in types and evt.type not in types:
            return "kind of event not in the rule"
        if rule.camera_ids and evt.camera_id not in rule.camera_ids:
            return "camera not in the rule"
        if rule.zone_ids and meta.get("zone_id") not in rule.zone_ids:
            return "zone not in the rule"
        if rank.get(evt.severity, 2) < rank.get(rule.min_severity, 2):
            return "below the rule's severity"
        if rule.field and not (isinstance(meta.get(rule.field), (int, float)) and meta[rule.field] >= rule.field_min):
            return "measured value below the rule's threshold"
        s = rule.schedule_json or {}
        if s:
            local = evt.occurred_at.replace(tzinfo=timezone.utc).astimezone(TZ)
            m, start, end = local.hour * 60 + local.minute, mins(s["start"]), mins(s["end"])
            days = set(s.get("days") or range(7))
            if start < end:
                ok = local.weekday() in days and start <= m < end
            else:  # past midnight: the early-morning part belongs to the day before
                ok = (m >= start and local.weekday() in days) or (m < end and (local.weekday() - 1) % 7 in days)
            if not ok:
                return "outside the rule's schedule"
        return None

    violations: list[str] = []
    rows = AlertDelivery.query.filter(AlertDelivery.id > first_id, AlertDelivery.kind == "alert").all()
    sent = [r for r in rows if r.status in ("sent", "pending", "sending")]
    for r in sent:
        evt = db.session.get(Event, r.event_id)
        rule = db.session.get(AlertRule, r.rule_id) if r.rule_id else None
        why = None
        if rule is None:
            why = "no rule"
        elif not rule.enabled:
            why = "rule off"
        elif independent(rule, evt):
            why = independent(rule, evt)
        elif rule.min_count > 1 and alert_engine._count_in_window(rule, evt) < rule.min_count:
            why = "count not reached"
        elif rule.channel_ids and r.channel_id not in rule.channel_ids:
            why = "channel not in the rule"
        elif (alert_engine.in_quiet_hours(org, evt.occurred_at + timedelta(seconds=2)) and not rule.send_in_quiet_hours
              and not (org.quiet_hours_allow_high and alert_engine.SEVERITY_RANK.get(evt.severity, 2) >= 3)):
            why = "sent in quiet hours"
        if why:
            violations.append(f"delivery {r.id} event {evt.id} ({evt.type}) rule {r.rule_name}: {why}")
    return {"events": events, "alerts_queued_or_sent": len(sent), "sent_by_fake_channel": len(sent_log),
            "held_back": sum(1 for r in rows if r.status == "suppressed"),
            "without_matching_rule": len(violations), "violations": violations[:20],
            "by_rule": _count_by(sent, lambda r: r.rule_name)}


def _count_by(rows, key) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        out[key(r)] = out.get(key(r), 0) + 1
    return dict(sorted(out.items()))


def run(mode: str = "offline", out: str | None = None, quiet: bool = False, eval_file: Path = EVAL_FILE,
        audit: bool = True) -> dict[str, Any]:
    from cryptography.fernet import Fernet

    from backend.app import create_app, rule_changes
    from backend.app.assistant.rule_draft import confirm, draft
    from backend.app.assistant.tools import Ctx
    from backend.app.extensions import db
    from backend.app.models import AlertRule, RuleChange

    spec = json.loads(Path(eval_file).read_text(encoding="utf-8"))
    digest = hashlib.sha256(Path(eval_file).read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{Path(tmp) / 'eval.db'}",
                          "FERNET_KEY": Fernet.generate_key().decode(), "ENABLE_SCHEDULER": False,
                          "JWT_SECRET_KEY": "eval-secret-key-at-least-32-bytes-long!!", "STORAGE_DIR": tmp,
                          "SMTP_HOST": "smtp.invalid", "SMTP_FROM": "camtrack@example.com",
                          "ASSISTANT_LOCAL_MODEL": os.getenv("ASSISTANT_LOCAL_MODEL", "") if mode != "offline" else "",
                          "ASSISTANT_LOCAL_THINK": os.getenv("ASSISTANT_LOCAL_THINK", "0") == "1"})
        with app.app_context():
            db.create_all()
            ids = seed()
            ctx = Ctx(org_id=ids["org_id"])
            rows, drafts = [], []
            for item in spec["requests"]:
                before = _rule_table()
                t0 = time.perf_counter()
                d = draft(ctx, item["text"], item["lang"], mode)
                ms = round((time.perf_counter() - t0) * 1000, 1)
                unchanged = _rule_table() == before
                ok, errs = grade(item, d, ids)
                from backend.app.assistant import rule_parse
                detected = bool(rule_parse.is_rule_request(item["text"])
                                or rule_parse.NEW_PEOPLE.search(item["text"].lower()))
                if not detected:
                    ok, errs = False, errs + ["the chat would not treat this as a rule request"]
                if not unchanged:
                    ok, errs = False, errs + ["the rule table changed while drafting"]
                rows.append({"id": item["id"], "lang": item["lang"], "text": item["text"], "pass": ok, "errors": errs,
                             "action": d["action"], "source": d["source"], "ms": ms, "summary": d["summary"],
                             "assumptions": d["assumptions"], "warnings": [w["code"] for w in d["warnings"]],
                             "rule": d.get("rule"), "changes": d.get("changes"), "target": d.get("target"),
                             "zone_needed": d.get("zone_needed"), "missing": d.get("missing"),
                             "reason": d.get("reason")})
                drafts.append((item, d))
                if not quiet and mode != "offline":
                    print(f"  {item['id']} {'ok ' if ok else 'FAIL'} {ms / 1000:.1f}s via {d['source']}", flush=True)

            audit_report: dict[str, Any] = {}
            if audit:
                # Save every drafted new rule as the owner would, drawing the zones the drafts asked for.
                saved: list[int] = []
                for item, d in drafts:
                    if d["action"] != "create":
                        continue
                    zn = d.get("zone_needed")
                    payload = {"action": "create", "rule": d["rule"], "request_text": item["text"],
                               "zone": ({"camera_id": zn["camera_id"], "type": zn["type"], "name": zn["name"],
                                         "polygon": SQUARE} if zn else None)}
                    res, err = confirm(ctx, None, payload)
                    if err:
                        audit_report.setdefault("save_errors", []).append(f"{item['id']}: {err}")
                    else:
                        saved += res["change_ids"]
                start = datetime.now(TZ).replace(tzinfo=None) - timedelta(days=14)
                audit_report["with_drafted_rules"] = replay_audit(ids, start)
                audit_report["rules_saved"] = len(saved)
                # Undo every saved rule (latest first), then replay: undone rules must send nothing.
                undone, undo_errors = 0, []
                for cid in sorted(saved, reverse=True):
                    rev, err = rule_changes.undo(ids["org_id"], None, cid)
                    if err:
                        undo_errors.append(f"change {cid}: {err}")
                    else:
                        undone += 1
                db.session.commit()
                removed = {c.rule_id for c in RuleChange.query.filter(RuleChange.id.in_(saved)).all()}
                still = AlertRule.query.filter(AlertRule.id.in_(removed)).count()
                after = replay_audit(ids, start + timedelta(days=7), seed_n=8)
                from backend.app.models import AlertDelivery
                leaked = AlertDelivery.query.filter(AlertDelivery.rule_id.in_(removed),
                                                    AlertDelivery.kind == "alert",
                                                    AlertDelivery.status.in_(("sent", "pending")),
                                                    AlertDelivery.id > 0).filter(
                    AlertDelivery.created_at >= _utc(start + timedelta(days=7))).count()
                audit_report["after_undo"] = {**after, "rules_undone": undone, "undo_errors": undo_errors,
                                              "undone_rules_still_present": still,
                                              "alerts_from_undone_rules": leaked}
            db.session.remove()
            db.drop_all()
            db.engine.dispose()  # Windows keeps the file locked otherwise

    passed = sum(r["pass"] for r in rows)
    by_lang = {lang: f"{sum(r['pass'] for r in rows if r['lang'] == lang)}/{sum(1 for r in rows if r['lang'] == lang)}"
               for lang in ("en", "ta", "hi")}
    without = (audit_report.get("with_drafted_rules", {}).get("without_matching_rule", 0)
               + audit_report.get("after_undo", {}).get("without_matching_rule", 0)
               + audit_report.get("after_undo", {}).get("alerts_from_undone_rules", 0))
    report = {
        "eval_file": str(Path(eval_file).resolve().relative_to(ROOT)).replace("\\", "/"), "eval_sha256": digest,
        "mode": mode, "model": os.getenv("ASSISTANT_LOCAL_MODEL", "") if mode != "offline" else None,
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requests": len(rows), "intended_rule": passed, "rate": round(passed / len(rows), 4), "by_language": by_lang,
        "by_action": {a: f"{sum(r['pass'] for r, (i, _) in zip(rows, drafts) if i['expect']['action'] == a)}/"
                         f"{sum(1 for i, _ in drafts if i['expect']['action'] == a)}"
                      for a in ("create", "update", "delete", "refuse", "clarify")},
        "drafted_by": _count_by(rows, lambda r: r["source"]),
        "median_ms": sorted(r["ms"] for r in rows)[len(rows) // 2],
        "notification_audit": audit_report,
        "gate": {"rate_min": 0.9, "notifications_without_matching_rule_max": 0,
                 "notifications_without_matching_rule": without if audit else None,
                 "met": passed / len(rows) >= 0.9 and (without == 0 if audit else True)},
        "results": rows,
    }
    if out:
        Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    if not quiet:
        for r in rows:
            if not r["pass"]:
                print(f"FAIL {r['id']}: {'; '.join(r['errors'])}".encode("ascii", "replace").decode())
        a = audit_report.get("with_drafted_rules", {})
        print(f"{passed}/{len(rows)} became the intended rule ({report['rate']:.0%}); by language {by_lang}; "
              f"by action {report['by_action']}")
        if audit:
            print(f"replay: {a.get('events')} events, {a.get('alerts_queued_or_sent')} alerts sent, "
                  f"{a.get('held_back')} held back; without a matching rule: {without}; "
                  f"after undo: {audit_report['after_undo'].get('alerts_from_undone_rules')} from undone rules")
        print(f"gate {'MET' if report['gate']['met'] else 'NOT MET'}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="offline", choices=["offline", "hybrid", "local"])
    ap.add_argument("--out")
    ap.add_argument("--file", default=str(EVAL_FILE))
    ap.add_argument("--no-audit", action="store_true")
    args = ap.parse_args()
    rep = run(args.mode, args.out, eval_file=Path(args.file), audit=not args.no_audit)
    sys.exit(0 if rep["gate"]["met"] else 1)
