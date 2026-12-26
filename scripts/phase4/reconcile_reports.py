"""Phase 4 gate check: every daily and weekly report matches the event log, on a copy of a real database.

    .venv\\Scripts\\python.exe scripts\\phase4\\reconcile_reports.py local\\soak\\quick3\\server\\soak.db [more.db ...]

Each SQLite file is copied (with SQLite's backup API, read-only) to a temporary folder first, brought to the
current schema with the migrations, and then, for every shop, every local calendar day and ISO week that holds an
event is checked: the report's total and fingerprint of event ids must equal what the Events page's API returns
for the same window when paged 50 at a time. Prints one line per shop and a total; exit code 1 on any mismatch.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def check(db_file: Path) -> tuple[int, int]:
    from cryptography.fernet import Fernet
    from flask_jwt_extended import create_access_token
    from flask_migrate import stamp, upgrade
    from sqlalchemy import inspect

    from backend.app import create_app
    from backend.app.alerts import org_zone, to_local
    from backend.app.extensions import db
    from backend.app.models import Event, Organization, User
    from backend.app.reports import period_report

    tmp = Path(tempfile.mkdtemp(prefix="camtrack-reconcile-"))
    copy = tmp / "copy.db"
    import sqlite3

    # SQLite's backup API through a read-only connection: includes writes still in the -wal file, which a plain
    # file copy would miss, and never writes to the original.
    src = sqlite3.connect(f"file:{db_file.resolve().as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(copy)
    src.backup(dst)
    src.close()
    dst.close()
    os.environ["SKIP_CREATE_ALL"] = "1"
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{copy.as_posix()}",
                      "FERNET_KEY": Fernet.generate_key().decode(), "JWT_SECRET_KEY": os.urandom(32).hex(),
                      "STORAGE_DIR": str(tmp / "storage"), "ENABLE_SCHEDULER": False})
    checked = bad = 0
    with app.app_context():
        mig = str(ROOT / "migrations")
        if "alembic_version" not in inspect(db.engine).get_table_names():
            stamp(directory=mig, revision="a6b7c8d9e0f1")  # made by create_all at the Phase 3 schema
        upgrade(directory=mig)
        client = app.test_client()
        for org in Organization.query.order_by(Organization.id).all():
            user = User.query.filter_by(organization_id=org.id).first()
            if user is None:
                continue
            hdr = {"Authorization": "Bearer " + create_access_token(
                identity=str(user.id), additional_claims={"org_id": org.id, "role": user.role})}
            zone = org_zone(org)
            days = sorted({to_local(e.occurred_at, zone).date() for e in
                           Event.query.filter_by(organization_id=org.id).with_entities(Event.occurred_at)})
            windows = [("day", d) for d in days] + [("week", d) for d in sorted({d - timedelta(days=d.weekday()) for d in days})]
            org_bad, total_events = 0, Event.query.filter_by(organization_id=org.id).count()
            day_sum = 0
            for period, day in windows:
                rep = period_report(org.id, period, day)
                ids, cursor = [], None
                while True:
                    url = f"/api/events?start={quote(rep['start'])}&end={quote(rep['end'])}&limit=50" + \
                        (f"&before={quote(cursor)}" if cursor else "")
                    page = client.get(url, headers=hdr).get_json()
                    ids += [e["id"] for e in page["events"]]
                    cursor = page["next_cursor"]
                    if not cursor:
                        break
                ok = (rep["total_events"] == page["total"] == len(ids) and rep["event_ids_sha256"] ==
                      hashlib.sha256(",".join(map(str, sorted(ids))).encode()).hexdigest())
                checked += 1
                if period == "day":
                    day_sum += rep["total_events"]
                if not ok:
                    org_bad += 1
                    print(f"  MISMATCH shop {org.id} {period} {day}: report {rep['total_events']}, events page {len(ids)}")
            if day_sum != total_events:
                org_bad += 1
                print(f"  MISMATCH shop {org.id}: days add up to {day_sum}, the shop has {total_events} events")
            bad += org_bad
            print(f"{db_file}: shop {org.id} ({zone.key}): {total_events} events, {len(days)} day(s) and "
                  f"{len(windows) - len(days)} week(s) checked, {org_bad} mismatch(es)")
        db.session.remove()
        db.engine.dispose()
    shutil.rmtree(tmp, ignore_errors=True)
    return checked, bad


def main() -> int:
    files = [Path(a) for a in sys.argv[1:]]
    if not files:
        print(__doc__)
        return 2
    checked = bad = 0
    for f in files:
        c, b = check(f)
        checked, bad = checked + c, bad + b
    print(f"TOTAL: {checked} report windows checked, {bad} mismatch(es)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
