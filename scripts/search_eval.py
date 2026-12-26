"""Phase 10: run the labelled search queries (tests/fixtures/search_queries_v1.json) and report precision.

The events are synthetic and the queries were written by the developer, so this measures the query parser on
known phrasings: a regression check, not search quality on the owner's real footage. Real precision comes from the
owner's "right / wrong result" marks (GET /api/search/precision).

    python scripts/search_eval.py [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "search_queries_v1.json"


def load() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def seed(org_id: int, data: dict) -> dict[str, int]:
    """Create the fixture's site, cameras, zones and events for org_id. Returns event key -> id."""
    from backend.app.extensions import db
    from backend.app.models import Camera, Event, Organization, Site, Zone

    tz = ZoneInfo(data["timezone"])
    org = db.session.get(Organization, org_id)
    org.timezone = data["timezone"]
    site = Site(organization_id=org_id, name="Search test shop", timezone=data["timezone"])
    db.session.add(site)
    db.session.flush()
    cams = {}
    for name in data["cameras"]:
        cam = Camera(organization_id=org_id, site_id=site.id, name=name, rtsp_url_encrypted="x",
                     rtsp_url_masked="rtsp://***@127.0.0.1/")
        db.session.add(cam)
        db.session.flush()
        cams[name] = cam
    for z in data["zones"]:
        db.session.add(Zone(organization_id=org_id, camera_id=cams[z["camera"]].id, name=z["name"], type=z["type"],
                            polygon_json=[]))
    ids = {}
    for e in data["events"]:
        local = datetime.fromisoformat(e["at"]).replace(tzinfo=tz)
        utc = local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        evt = Event(organization_id=org_id, camera_id=cams[e["camera"]].id, type=e["type"], severity=e["severity"],
                    occurred_at=utc, meta_json=e["meta"], feedback=e.get("feedback"))
        db.session.add(evt)
        db.session.flush()
        ids[e["key"]] = evt.id
    db.session.commit()
    return ids


def evaluate(org_id: int, data: dict, ids: dict[str, int]) -> dict:
    from backend.app import smart_search

    tz = ZoneInfo(data["timezone"])
    now_utc = datetime.fromisoformat(data["now_local"]).replace(tzinfo=tz).astimezone(ZoneInfo("UTC"))
    by_id = {v: k for k, v in ids.items()}
    rows = []
    returned_total = right_total = expected_total = found_total = exact = 0
    for item in data["queries"]:
        res = smart_search.run(item["q"], org_id, limit=200, now_utc=now_utc.replace(tzinfo=None))
        got = sorted((by_id.get(e["id"], f"?{e['id']}") for e in res["events"]), key=lambda k: (len(k), k))
        want = sorted(item["expect"], key=lambda k: (len(k), k))
        right = len(set(got) & set(want))
        nu_ok = all(w in res["not_understood"] for w in item.get("not_understood", []))
        ok = set(got) == set(want) and nu_ok
        exact += ok
        returned_total += len(got)
        right_total += right
        expected_total += len(want)
        found_total += right
        rows.append({"q": item["q"], "ok": ok, "got": got, "expect": want,
                     "understood": [c["label"] for c in res["understood"]], "not_understood": res["not_understood"]})
    return {
        "queries": len(rows),
        "exact_queries": exact,
        "exact_pct": round(100.0 * exact / len(rows), 1),
        "results_returned": returned_total,
        "results_right": right_total,
        "precision_pct": round(100.0 * right_total / returned_total, 1) if returned_total else None,
        "recall_pct": round(100.0 * found_total / expected_total, 1) if expected_total else None,
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the full result here")
    args = ap.parse_args()
    from cryptography.fernet import Fernet

    from backend.app import create_app
    from backend.app.extensions import db
    from backend.app.models import Organization

    with tempfile.TemporaryDirectory() as tmp:
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                          "FERNET_KEY": Fernet.generate_key().decode(), "JWT_SECRET_KEY": "x" * 40,
                          "STORAGE_DIR": str(Path(tmp) / "storage"), "ENABLE_SCHEDULER": False})
        with app.app_context():
            db.create_all()
            org = Organization(name="Search eval")
            db.session.add(org)
            db.session.commit()
            data = load()
            ids = seed(org.id, data)
            result = evaluate(org.id, data, ids)
    for r in result["rows"]:
        mark = "ok  " if r["ok"] else "MISS"
        print(f"{mark} {r['q']!r}: got {r['got']} want {r['expect']}  understood={r['understood']} "
              f"not_understood={r['not_understood']}")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
