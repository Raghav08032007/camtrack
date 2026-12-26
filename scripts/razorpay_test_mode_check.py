"""Check CamTrack's billing against Razorpay TEST MODE with the owner's own test keys (Phase 12).

Run it after putting these in .env (never paste them into a chat):
    RAZORPAY_KEY_ID=rzp_test_...        RAZORPAY_KEY_SECRET=...
    BILLING_PLANS=[{"key": "...", "name": "...", "razorpay_plan_id": "plan_...", "inr_per_camera": ...,
                    "period": "monthly", "total_count": 12}]

    python scripts/razorpay_test_mode_check.py            # read-only checks
    python scripts/razorpay_test_mode_check.py --create   # also creates one test subscription and cancels it

What it checks, each printed as PASS or FAIL:
1. The keys are TEST keys (rzp_test_). It refuses live keys.
2. Every plan in BILLING_PLANS exists in Razorpay and charges what BILLING_PLANS says (amount in paise, period).
3. With --create: a subscription for 1 camera is created through CamTrack's own code path, then cancelled at once.
Webhooks cannot reach this PC from Razorpay (test mode does not call localhost); docs/BILLING.md says how to test them.
Keys are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--create", action="store_true", help="create one test subscription and cancel it")
    args = ap.parse_args()
    _load_env()
    results: list[tuple[str, bool, str]] = []

    key_id = os.getenv("RAZORPAY_KEY_ID", "")
    if not key_id or not os.getenv("RAZORPAY_KEY_SECRET"):
        print("FAIL keys: RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are not in .env")
        return 1
    if not key_id.startswith("rzp_test_"):
        print("FAIL keys: these are not test keys (rzp_test_...). This script only runs in test mode.")
        return 1
    results.append(("test keys", True, "rzp_test_ key found"))

    from flask import Flask

    from backend.app import billing

    app = Flask("razorpay-check")
    with app.app_context():
        plans = billing.plans()
        results.append(("plans configured", bool(plans), f"{len(plans)} plan(s) in BILLING_PLANS"))
        for p in plans:
            try:
                remote = billing.razorpay("GET", f"/v1/plans/{p['razorpay_plan_id']}")
                item = remote.get("item") or {}
                same = (int(item.get("amount") or -1) == round(p["inr_per_camera"] * 100)
                        and str(remote.get("period")) == p["period"] and str(item.get("currency")) == "INR")
                results.append((f"plan {p['key']}", same,
                                f"Razorpay: {item.get('amount')} paise per {remote.get('period')}; "
                                f"BILLING_PLANS: {round(p['inr_per_camera'] * 100)} paise per {p['period']}"))
            except RuntimeError as exc:
                results.append((f"plan {p['key']}", False, str(exc)))

        if args.create and plans:
            p = plans[0]
            try:
                sub = billing.razorpay("POST", "/v1/subscriptions", {
                    "plan_id": p["razorpay_plan_id"], "total_count": p["total_count"], "quantity": 1,
                    "customer_notify": 0, "notes": {"purpose": "CamTrack test-mode check"}})
                ok = str(sub.get("id", "")).startswith("sub_") and sub.get("status") == "created"
                results.append(("create subscription", ok, f"status {sub.get('status')}, payment page "
                                f"{'present' if sub.get('short_url') else 'missing'}"))
                done = billing.razorpay("POST", f"/v1/subscriptions/{sub['id']}/cancel", {"cancel_at_cycle_end": 0})
                results.append(("cancel subscription", done.get("status") == "cancelled", f"status {done.get('status')}"))
            except (RuntimeError, KeyError) as exc:
                results.append(("create subscription", False, str(exc)))

    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
    out = ROOT / "local" / "phase12_razorpay_test_mode.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps([{"check": n, "pass": o, "detail": d} for n, o, d in results], indent=1), encoding="utf-8")
    print(f"Saved to {out}")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
