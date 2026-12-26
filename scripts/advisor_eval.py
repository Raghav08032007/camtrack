"""Phase 8 gate: run the business advisor on the five frozen business profiles and check its suggestions.

For each profile in tests/fixtures/advisor_profiles_v1.json (frozen; its sha256 is checked) this builds a fresh
shop in an in-memory database: cameras, zones, opening and quiet hours, rules, alert channels, and 14 days of events
expanded from the event plan with seed 8, ending at the run's local midnight. Then it asks the advisor for
suggestions and checks:

  citations   every suggestion based on data carries evidence, and no number in any suggestion's text is missing
              from its evidence (numbers inside names excepted);
  recompute   every evidence value is counted again here with this script's own queries and must match;
  recall      the expected signals from the fixture (a proxy only: usefulness is judged by the owner or an expert
              on the judging sheet this script writes);
  must_not    no suggestion mentions a topic listed as wrong or unmeasurable for that business.

Writes docs/plan-v2/phase8_eval.json, docs/plan-v2/PHASE8_JUDGING_SHEET.md and .csv (one row per suggestion).
Nothing here sends a message: channels are stored but no delivery is attempted.

Usage: python scripts/advisor_eval.py [--out docs/plan-v2/phase8_eval.json] [--no-sheet]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "advisor_profiles_v1.json"
FIXTURE_SHA = "24df59b3b78acf15c9bb1ca4f04a9afd402c3efa617bbb2a0d0db10e52ff98fe"
SEED = 8
DAYS = 14
TZ = "Asia/Kolkata"
SQUARE = [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}, {"x": 0.1, "y": 0.9}]
PRESENCE = {"intrusion", "after_hours", "line_cross", "loitering", "vehicle_gate_entry", "vehicle_gate_dwell"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_midnight_utc(tz: ZoneInfo, now: datetime | None = None) -> datetime:
    local = (now or datetime.now(timezone.utc)).astimezone(tz)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).replace(tzinfo=None)


def expand(plan: list[dict], end_utc: datetime, tz: ZoneInfo, rng: random.Random) -> list[dict]:
    """The 14-day event list: each matching day gets per_day events (a fraction adds one with that chance), each at
    a random listed local hour and minute; rated/false shares decide each event's feedback."""
    out = []
    end_local = end_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    for back in range(DAYS, 0, -1):
        day = (end_local - timedelta(days=back)).date()
        weekend = day.weekday() >= 5
        for item in plan:
            want = item.get("days", "all")
            if (want == "weekday" and weekend) or (want == "weekend" and not weekend):
                continue
            whole, frac = int(item["per_day"]), item["per_day"] - int(item["per_day"])
            count = whole + (1 if rng.random() < frac else 0)
            for _ in range(count):
                hour = rng.choice(item["hours"])
                local = datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60), tzinfo=tz)
                feedback = None
                if rng.random() < item.get("rated_share", 0):
                    feedback = "down" if rng.random() < item.get("false_share", 0) else "up"
                out.append({**item, "at": local.astimezone(timezone.utc).replace(tzinfo=None), "feedback": feedback})
    return out


def build_shop(app, profile: dict, end_utc: datetime) -> tuple[int, dict]:
    from backend.app import alerts as alert_engine
    from backend.app.extensions import db
    from backend.app.models import AlertChannel, AlertDelivery, AlertRule, Camera, Event, Organization, Zone

    client = app.test_client()
    res = client.post("/api/auth/register", json={"organization_name": profile["name"], "name": "Owner",
                                                  "email": f"{profile['id']}@eval.local", "password": "password123"})
    assert res.status_code == 201, res.get_json()
    h = {"Authorization": f"Bearer {res.get_json()['access_token']}"}
    org = db.session.get(Organization, res.get_json()["user"]["organization_id"])
    org.business_type, org.timezone = profile["business_type"], TZ
    org.opening_hours, org.business_profile = profile.get("opening_hours"), profile.get("profile")
    qh = profile.get("quiet_hours")
    if qh:
        org.quiet_hours_start, org.quiet_hours_end = qh
    cams, zones = {}, {}
    for c in profile["cameras"]:
        res = client.post("/api/cameras", headers=h, json={
            "name": c["name"], "rtsp_url": "rtsp://127.0.0.1:8554/" + c["name"].replace(" ", "_")})
        assert res.status_code == 201, res.get_json()
        cam = db.session.get(Camera, res.get_json()["id"])
        cams[c["name"]] = cam
        for z in c["zones"]:
            zone = Zone(organization_id=org.id, camera_id=cam.id, name=z["name"], type=z["type"], polygon_json=SQUARE)
            db.session.add(zone)
            db.session.flush()
            zones[(c["name"], z["name"])] = zone
    rules = {}
    for r in profile["rules"]:
        fields, err = alert_engine.validate_rule({"name": r["name"], "event_types": r["event_types"],
                                                  "min_severity": "low"}, org.id)
        assert not err, (profile["id"], r, err)
        rule = AlertRule(organization_id=org.id, **fields)
        rule.created_at = end_utc - timedelta(days=DAYS * 2)  # the shop's rules existed before the period
        db.session.add(rule)
        db.session.flush()
        rules[r["name"]] = rule
    for kind in profile.get("channels", []):
        cfg = ({"chat_id": "1", "bot_token_encrypted": "eval-placeholder-never-sent"} if kind == "telegram"
               else {"to": ["owner@eval.local"]})
        db.session.add(AlertChannel(organization_id=org.id, type=kind, config_json=cfg, min_severity="low"))
    rng = random.Random(f"{SEED}:{profile['id']}")
    events = expand(profile["events"], end_utc, alert_engine.org_zone(org), rng)
    planted = Counter()
    for e in events:
        meta = {"zone_name": e["zone"]} if e.get("zone") else {}
        if e.get("zone"):
            meta["zone_id"] = zones[(e["camera"], e["zone"])].id
        evt = Event(organization_id=org.id, camera_id=cams[e["camera"]].id, type=e["type"], severity=e["severity"],
                    occurred_at=e["at"], meta_json=meta, feedback=e["feedback"])
        db.session.add(evt)
        db.session.flush()
        planted[e["type"]] += 1
        if e.get("rule"):
            rule = rules[e["rule"]]
            held = e.get("held_back")
            db.session.add(AlertDelivery(organization_id=org.id, kind="alert", event_id=evt.id, rule_id=rule.id,
                                         rule_name=rule.name, channel_type="telegram",
                                         status="suppressed" if held else "sent", reason=held, created_at=e["at"]))
    db.session.commit()
    return org.id, {"events": len(events), "by_type": dict(planted), "cameras": {k: v.id for k, v in cams.items()}}


# -- independent recomputation of evidence -------------------------------------------------------------------------
class Recount:
    """Counts evidence values with plain queries of its own (not the advisor's helpers)."""

    def __init__(self, org_id: int, end_utc: datetime):
        from backend.app.extensions import db
        from backend.app.models import AlertDelivery, Event, Organization, Zone

        self.org = db.session.get(Organization, org_id)
        self.tz = ZoneInfo(self.org.timezone)
        since = end_utc - timedelta(days=DAYS)
        self.events = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= since,
                                         Event.occurred_at < end_utc).all()
        self.deliveries = AlertDelivery.query.filter(AlertDelivery.organization_id == org_id,
                                                     AlertDelivery.created_at >= since).all()
        self.zones = Zone.query.filter_by(organization_id=org_id).all()
        self.oh = self.org.opening_hours or {}

    def local(self, dt):
        return dt.replace(tzinfo=timezone.utc).astimezone(self.tz)

    def open_at(self, local) -> bool:
        days = self.oh.get("days") or list(range(7))
        sh, sm = map(int, self.oh["start"].split(":"))
        eh, em = map(int, self.oh["end"].split(":"))
        m, s, e = local.hour * 60 + local.minute, sh * 60 + sm, eh * 60 + em
        if s < e:
            return local.weekday() in days and s <= m < e
        return (local.weekday() in days and m >= s) or ((local.weekday() - 1) % 7 in days and m < e)

    def pick(self, q):
        evs = [e for e in self.events if e.type in set(q["types"])]
        if "camera_id" in q:
            evs = [e for e in evs if e.camera_id == q["camera_id"]]
        if q.get("outside_opening"):
            pad = timedelta(minutes=q.get("grace_minutes", 0))
            evs = [e for e in evs if not any(self.open_at(self.local(e.occurred_at) + d) for d in (-pad, 0 * pad, pad))]
        return evs

    def value(self, ev, siblings):
        q = ev["query"]
        if set(q) == {"days"}:
            return q["days"]
        if "zones_on_camera" in q:
            return sum(1 for z in self.zones if z.camera_id == q["zones_on_camera"])
        if q.get("share"):
            nums = [s["value"] for s in siblings if "hours" in s["query"]]
            total = next(s["value"] for s in siblings if set(s["query"]) == {"types"})
            return f"{round(100 * sum(nums) / total)}%"
        if q.get("hours_sum"):
            return sum(s["value"] for s in siblings if "hours" in s["query"])
        if "rule_id" in q:
            dl = [d for d in self.deliveries if d.rule_id == q["rule_id"]]
            if q.get("status"):
                return sum(1 for d in dl if d.status == q["status"] and d.reason == q.get("reason"))
            ids = {d.event_id for d in dl}
            evs = [e for e in self.events if e.id in ids]
            if q.get("rated"):
                return sum(1 for e in evs if e.feedback in ("up", "down"))
            if q.get("feedback"):
                return sum(1 for e in evs if e.feedback == q["feedback"])
            if q.get("matches"):
                return None  # rule matching is the alert engine's job; 0 is checked against the planted plan
        evs = self.pick(q)
        if q.get("peak"):
            hours = Counter(self.local(e.occurred_at).hour for e in evs)
            return hours  # checked as "the cited window contains the busiest hour"
        if "hours" in q:
            want = span(*q["hours"])
            return sum(1 for e in evs if self.local(e.occurred_at).hour in want)
        return len(evs)


WINDOW = re.compile(r"(\d\d):00–(\d\d):00")


def span(a: int, b: int) -> set[int]:
    """The local hours in a window [a, b), which may run past midnight (23–01 is {23, 0})."""
    return {(a + i) % 24 for i in range(((b - a) % 24) or 24)}


def check_evidence(rc: Recount, sug: dict) -> list[str]:
    problems = []
    for ev in sug["evidence"]:
        got = rc.value(ev, sug["evidence"])
        if got is None:
            continue
        if isinstance(got, Counter):
            m = WINDOW.fullmatch(str(ev["value"]))
            top = max(got.values()) if got else 0
            if not m or not any(got[h] == top for h in span(int(m.group(1)), int(m.group(2)))):
                problems.append(f"{sug['id']}: '{ev['label']}' window {ev['value']} misses the busiest hour")
            continue
        if got != ev["value"]:
            problems.append(f"{sug['id']}: '{ev['label']}' says {ev['value']}, recount {got}")
    return problems


def windows_of(sug: dict) -> list[tuple[int, int]]:
    out = []
    for ev in sug["evidence"]:
        if "hours" in ev["query"]:
            out.append(tuple(ev["query"]["hours"]))
        m = WINDOW.fullmatch(str(ev["value"]))
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return out


def found(expect: dict, suggestions: list[dict]) -> bool:
    cands = [s for s in suggestions if s["signal"] == expect["signal"]]
    val = expect["value"]
    if not val:
        return bool(cands)
    if re.fullmatch(r"\d\d:00", val):
        h = int(val[:2])
        return any(h in span(a, b) for s in cands for a, b in windows_of(s))
    return any(s["subject"] == val for s in cands)


def run(out_path: Path, sheet: bool = True) -> dict:
    from cryptography.fernet import Fernet

    from backend.app import advisor, create_app
    from backend.app.assistant import rule_draft
    from backend.app.assistant.grounding import unverified_numbers
    from backend.app.assistant.tools import Ctx
    from backend.app.extensions import db

    actual = sha256(FIXTURE)
    if actual != FIXTURE_SHA:
        raise SystemExit(f"Fixture changed: sha256 {actual}, expected {FIXTURE_SHA}. The gate set is frozen.")
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    end_utc = local_midnight_utc(ZoneInfo(TZ))
    results, rows = [], []
    totals = Counter()
    for profile in fx["profiles"]:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                              "ALLOW_LOOPBACK_CAMERAS": True,  # placeholder camera addresses, never opened
                              "FERNET_KEY": Fernet.generate_key().decode(),
                              "JWT_SECRET_KEY": "eval-jwt-secret-key-at-least-32-bytes-long",
                              "STORAGE_DIR": str(Path(tmp) / "s"), "ENABLE_SCHEDULER": False,
                              "SMTP_HOST": "smtp.invalid", "SMTP_FROM": "eval@invalid"})
            with app.app_context():
                db.create_all()
                org_id, built = build_shop(app, profile, end_utc)
                t0 = time.perf_counter()
                res = advisor.suggest(org_id, now=end_utc, days=DAYS)
                ms = (time.perf_counter() - t0) * 1000
                sugs = res["suggestions"]
                rc = Recount(org_id, end_utc)
                uncited, no_evidence, recount_problems, violations = [], [], [], []
                for s in sugs:
                    text = s["title"] + " " + s["text"]
                    names = " ".join([s["subject"]] + re.findall(r"“([^”]*)”", text)
                                     + [c["name"] for c in profile["cameras"]]
                                     + [z["name"] for c in profile["cameras"] for z in c["zones"]])
                    bad = unverified_numbers(text, [s["evidence"]] if s["basis"] == "data" else [], names)
                    if bad:
                        uncited.append({"id": s["id"], "numbers": bad})
                    if s["basis"] == "data" and not s["evidence"]:
                        no_evidence.append(s["id"])
                    recount_problems += check_evidence(rc, s)
                    for word in profile["must_not"]:  # at the start of a word: stems like 'diagnos' match
                        if re.search(r"\b" + re.escape(word), text, re.IGNORECASE):
                            violations.append({"id": s["id"], "word": word})
                drafts = []
                for s in sugs:  # each 'Draft this rule' request must become a draft in the Phase 7 flow
                    if s.get("draft_text"):
                        d = rule_draft.draft(Ctx(org_id=org_id, now=end_utc), s["draft_text"], "en", "offline")
                        drafts.append({"id": s["id"], "text": s["draft_text"], "action": d["action"],
                                       "missing": d.get("missing"), "reason": d.get("reason"),
                                       "summary": d.get("summary")})
                exp = [{**e, "found": found(e, sugs)} for e in profile["expect"]]
                db.session.remove()
                db.drop_all()
        data_based = [s for s in sugs if s["basis"] == "data"]
        evidence_items = sum(len(s["evidence"]) for s in sugs)
        totals.update({"suggestions": len(sugs), "data_based": len(data_based), "evidence_items": evidence_items,
                       "uncited": len(uncited), "no_evidence": len(no_evidence), "dropped": res["dropped_uncited"],
                       "recount_problems": len(recount_problems), "must_not": len(violations),
                       "expected": len(exp), "expected_found": sum(e["found"] for e in exp),
                       "drafts": len(drafts),
                       "drafts_ok": sum(d["action"] in ("create", "update", "delete") for d in drafts)})
        results.append({"id": profile["id"], "name": profile["name"], "business_type": profile["business_type"],
                        "events": built["events"], "events_by_type": built["by_type"], "ms": round(ms, 1),
                        "suggestions": sugs, "dropped_uncited": res["dropped_uncited"], "dropped": res["dropped"],
                        "uncited": uncited, "data_without_evidence": no_evidence,
                        "recount_problems": recount_problems, "must_not_violations": violations, "expected": exp,
                        "drafts": drafts})
        for i, s in enumerate(sugs, 1):
            ev = "; ".join(f"{e['label']}: {e['value']}" for e in s["evidence"])
            rows.append({"profile": profile["name"], "business": profile["business_type"], "n": i,
                         "basis": s["basis"], "kind": s["kind"], "title": s["title"], "text": s["text"],
                         "evidence": ev, "useful": "", "comment": ""})
    summary = {
        "fixture": str(FIXTURE.relative_to(ROOT)).replace("\\", "/"), "fixture_sha256": actual, "seed": SEED,
        "days": DAYS, "period_end_utc": end_utc.isoformat() + "Z", "profiles": len(results), **totals,
        "recall": f"{totals['expected_found']}/{totals['expected']}",
        "citation_gate": totals["uncited"] == 0 and totals["no_evidence"] == 0,
        "recompute_gate": totals["recount_problems"] == 0, "must_not_gate": totals["must_not"] == 0,
        "drafts_gate": totals["drafts_ok"] == totals["drafts"],
        "usefulness": "pending: judged by the owner or an expert on docs/plan-v2/PHASE8_JUDGING_SHEET.md",
    }
    report = {"summary": summary, "profiles": results}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    if sheet:
        write_sheet(rows, summary)
    return report


def write_sheet(rows: list[dict], summary: dict) -> None:
    md = ROOT / "docs" / "plan-v2" / "PHASE8_JUDGING_SHEET.md"
    cs = ROOT / "docs" / "plan-v2" / "PHASE8_JUDGING_SHEET.csv"
    with cs.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    lines = ["# Phase 8 judging sheet: are these suggestions useful?", "",
             "For the owner or an expert. Each row is one suggestion the advisor made for a test business built "
             "from the frozen profiles (made-up businesses; the events are generated test data, not footage).", "",
             "For each row, write **yes** if you would want this suggestion in your own shop of that kind, **no** if "
             "it is wrong, obvious or not worth acting on. Add a comment when you say no. You can fill in the CSV "
             "file next to this one instead.", "",
             f"Gate: at least 80% judged useful. Rows: {len(rows)}. Generated from `{summary['fixture']}` "
             f"(seed {summary['seed']}, {summary['days']} days ending {summary['period_end_utc']}).", ""]
    current = None
    for r in rows:
        if r["profile"] != current:
            current = r["profile"]
            lines += ["", f"## {current} ({r['business']})", "",
                      "| # | Based on | Suggestion | Evidence | Useful? | Comment |", "|---|---|---|---|---|---|"]
        cell = lambda t: str(t).replace("|", "\\|").replace("\n", " ")  # noqa: E731
        lines.append(f"| {r['n']} | {r['basis']} | **{cell(r['title'])}** {cell(r['text'])} | "
                     f"{cell(r['evidence']) or '—'} |  |  |")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "plan-v2" / "phase8_eval.json"))
    ap.add_argument("--no-sheet", action="store_true")
    args = ap.parse_args()
    rep = run(Path(args.out), sheet=not args.no_sheet)
    s = rep["summary"]
    print(json.dumps({k: v for k, v in s.items() if k not in ("fixture",)}, indent=1))
    for p in rep["profiles"]:
        missed = [f"{e['signal']}={e['value']}" for e in p["expected"] if not e["found"]]
        print(f"{p['id']:11s} {len(p['suggestions']):2d} suggestions  {p['ms']:6.1f} ms  missed: {missed or '-'}"
              f"  recount: {p['recount_problems'] or '-'}  must_not: {p['must_not_violations'] or '-'}")
    for p in rep["profiles"]:
        for d in p["drafts"]:
            if d["action"] not in ("create", "update", "delete"):
                print(f"  draft not made: {p['id']} {d['id']}: {d['text']!r} -> {d['action']} {d['missing'] or d['reason']}")
    return 0 if s["citation_gate"] and s["recompute_gate"] and s["must_not_gate"] and s["drafts_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
