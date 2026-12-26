"""Rotate FERNET_KEY: re-encrypt camera URLs, Telegram tokens, edge commands and *.enc files.

  1. Back up the database and STORAGE_DIR.
  2. Dry run (no writes):   python scripts/rotate_fernet_key.py
  3. Apply:                 python scripts/rotate_fernet_key.py --apply
     A new key is generated and written to .env only after everything re-encrypted cleanly.
     Pass --new-key-env NAME to use a key from an environment variable instead.
  4. Restart the backend.

Keys are never printed.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Write changes (default is a dry run)")
    ap.add_argument("--env-file", default=str(ROOT / ".env"))
    ap.add_argument("--new-key-env", default=None, help="Read the new key from this environment variable")
    args = ap.parse_args()

    from cryptography.fernet import Fernet
    from dotenv import load_dotenv

    load_dotenv(args.env_file)
    from backend.app import create_app
    from backend.app.key_rotation import replace_env_key, rotate_keys

    app = create_app({"ENABLE_SCHEDULER": False})
    old_key = app.config.get("FERNET_KEY") or ""
    new_key = os.environ.get(args.new_key_env, "") if args.new_key_env else Fernet.generate_key().decode()
    if not old_key or not new_key:
        raise SystemExit("Old or new key missing.")
    with app.app_context():
        report = rotate_keys(old_key, new_key, app.config.get("STORAGE_DIR"), apply=args.apply)
    print({k: v for k, v in report.items()})
    if report["errors"]:
        raise SystemExit("Nothing was changed: some values could not be decrypted (see errors).")
    if args.apply and not args.new_key_env:
        replace_env_key(args.env_file, new_key)
        print(f"New FERNET_KEY written to {args.env_file}. Restart the backend.")
    elif not args.apply:
        print("Dry run only. Re-run with --apply after backing up the database and storage folder.")


if __name__ == "__main__":
    main()
