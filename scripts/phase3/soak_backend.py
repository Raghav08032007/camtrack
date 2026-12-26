"""A CamTrack backend for soak tests: SQLite database, stored files and keys in one folder that is kept across
restarts, so the soak harness can stop and start the server (a server restart fault) without losing data.

    python scripts/phase3/soak_backend.py --data local/soak/<run>/server --port 5060

The keys are made once, for this throwaway test server only, and kept in that folder (git-ignored under local/).
Never point this at real data. It runs the same app as production with its background jobs on (offline checks),
on Werkzeug's threaded server (gunicorn does not run on Windows).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _keys(data: Path) -> dict[str, str]:
    path = data / "keys.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    from cryptography.fernet import Fernet

    keys = {"FERNET_KEY": Fernet.generate_key().decode(), "JWT_SECRET_KEY": os.urandom(32).hex()}
    path.write_text(json.dumps(keys), encoding="utf-8")
    return keys


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", required=True, help="folder for the database, files and keys (kept across restarts)")
    ap.add_argument("--port", type=int, default=5060)
    args = ap.parse_args()
    data = Path(args.data).resolve()
    data.mkdir(parents=True, exist_ok=True)
    keys = _keys(data)

    from werkzeug.serving import run_simple

    from backend.app import create_app

    app = create_app({
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(data / 'soak.db').as_posix()}",
        "FERNET_KEY": keys["FERNET_KEY"],
        "JWT_SECRET_KEY": keys["JWT_SECRET_KEY"],
        "STORAGE_DIR": str(data / "storage"),
        "ENABLE_SCHEDULER": True,
    })
    print(f"Soak backend on http://127.0.0.1:{args.port} (data in {data})", flush=True)
    run_simple("127.0.0.1", args.port, app, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
