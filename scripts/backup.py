"""Back up and restore the CamTrack server (see backend/app/backup.py). The server also backs itself up every day.

  python scripts/backup.py now                 make a backup
  python scripts/backup.py status              the newest backup, the last error, space used
  python scripts/backup.py check [FILE]        read a backup back completely (default: the newest)
  python scripts/backup.py drill [FILE]        restore into a throwaway database, compare every row, drop it
  python scripts/backup.py restore FILE --storage DIR
        restore into the EMPTY database in the environment variable RESTORE_DATABASE_URL; photos and clips go to DIR

Backups are encrypted with FERNET_KEY. Keep a copy of that key somewhere safe outside this computer, for example in a
password manager: without it no backup can be restored. The key and passwords are never printed.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["now", "status", "check", "drill", "restore"])
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--storage", type=Path)
    args = ap.parse_args()

    from dotenv import load_dotenv

    os.chdir(ROOT)
    load_dotenv(ROOT / ".env")
    os.environ["SKIP_CREATE_ALL"] = "1"
    from backend.app import backup, create_app

    app = create_app({"ENABLE_SCHEDULER": False})
    key = app.config["FERNET_KEY"]
    try:
        if args.action == "now":
            print(f"Backup made and checked: {backup.backup_now(app)}")
            return 0
        if args.action == "status":
            for name, value in backup.status(app).items():
                print(f"{name}: {value}")
            return 0
        path = args.file or next(iter(reversed(backup.backups(backup.folder_of(app)))), None)
        if path is None:
            raise backup.BackupError("There is no backup yet.")
        if args.action == "check":
            info = backup.check_backup(path, key)
        elif args.action == "drill":
            info = backup.drill(path, key, app.config["SQLALCHEMY_DATABASE_URI"])
        else:
            url = os.environ.get("RESTORE_DATABASE_URL")
            if not (args.file and url and args.storage):
                raise backup.BackupError("restore needs a FILE, --storage DIR and the environment variable RESTORE_DATABASE_URL.")
            info = backup.restore_backup(path, key, url, args.storage)
        rows = sum(t["rows"] for t in info["tables"].values())
        print(f"{args.action} OK: {path.name}, {len(info['tables'])} tables, {rows} rows, {len(info['media'])} photos and clips")
        return 0
    except backup.BackupError as exc:
        print(f"{args.action} FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
