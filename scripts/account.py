"""Help with accounts, for whoever runs the CamTrack server.

  python scripts/account.py reset-link EMAIL     a link to choose a new password, for someone who cannot get email.
                                                 Give it only to that person; it works once, for 30 minutes
  python scripts/account.py test-email ADDRESS   send a test email with the SMTP settings, and say what is wrong
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None, app=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["reset-link", "test-email"])
    ap.add_argument("address")
    args = ap.parse_args(argv)
    if app is None:
        from dotenv import load_dotenv

        os.chdir(ROOT)
        load_dotenv(ROOT / ".env")
        os.environ["SKIP_CREATE_ALL"] = "1"
        from backend.app import create_app

        app = create_app({"ENABLE_SCHEDULER": False})
    from backend.app import account_email as mail
    from backend.app.channels import Message
    from backend.app.extensions import db
    from backend.app.models import AuditLog, User

    address = args.address.strip().lower()
    with app.app_context():
        if args.action == "test-email":
            result = mail._send(address, Message(title="CamTrack test email", body="Email from your CamTrack server works."))
            if not result.ok:
                print(f"NOT SENT: {result.error}")
                return 1
            print(f"Sent to {address}. Check that it arrived, and not in the spam folder.")
            if not mail.email_on(app.config):
                print("PUBLIC_APP_URL is empty, so confirming addresses and resetting passwords by email stay off.")
            return 0
        user = User.query.filter_by(email=address).first()
        if user is None:
            print(f"There is no account with the email {address}.")
            return 1
        _row, secret = mail.new_secret(user, "reset", "")  # no address: this does not prove who owns the mailbox
        db.session.add(AuditLog(organization_id=user.organization_id, user_id=user.id, action="RESET_LINK_MADE",
                                detail=f"A password reset link for {address} was made on the server"))
        db.session.commit()
        print(f"Give this link only to {user.name}. It works once, for 30 minutes:\n{mail.reset_link(secret)}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
