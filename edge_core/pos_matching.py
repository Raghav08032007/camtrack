"""POS / Billing Data Matching for Human Review (Step 2).

For activities a camera model cannot directly observe (cash drawer intent,
concealment, scanned-vs-billed items), never emit automated accusations.
Instead, correlate POS CSV/webhook timestamps with counter staffing/activity
and flag mismatches for human review.
"""

from __future__ import annotations

import csv
import io
from typing import Any


def parse_pos_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse POS CSV rows expecting timestamp_sec (float), receipt_id, amount, event_kind."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows: list[dict[str, Any]] = []
    for row in reader:
        rows.append({
            "receipt_id": str(row.get("receipt_id") or row.get("bill_no") or "").strip(),
            "timestamp_sec": float(row.get("timestamp_sec") or 0.0),
            "amount": float(row.get("amount") or 0.0),
            "event_kind": str(row.get("event_kind") or "sale").strip().lower(),
        })
    return rows


def match_pos_with_counter_activity(
    pos_records: list[dict[str, Any]],
    counter_activity: list[dict[str, Any]],
    tolerance_seconds: float = 30.0,
) -> dict[str, Any]:
    """Match POS transactions against observed counter person/activity timestamps for human review."""
    review_items: list[dict[str, Any]] = []
    matched_count = 0

    for tx in pos_records:
        ts = float(tx.get("timestamp_sec", 0.0))
        near = [
            act for act in counter_activity
            if abs(float(act.get("timestamp_sec", 0.0)) - ts) <= tolerance_seconds
        ]
        staffed_near = any(bool(act.get("counter_staffed", False)) for act in near)
        if not near or not staffed_near:
            review_items.append({
                "receipt_id": tx.get("receipt_id"),
                "timestamp_sec": ts,
                "amount": tx.get("amount", 0.0),
                "event_kind": tx.get("event_kind", "sale"),
                "status": "needs_human_review",
                "reason": "POS transaction recorded while counter appeared unstaffed or lacked nearby activity",
            })
        else:
            matched_count += 1

    return {
        "total_pos_records": len(pos_records),
        "matched_count": matched_count,
        "review_required_count": len(review_items),
        "review_items": review_items,
        "policy_note": "Data matching for human review only; no automated accusation.",
    }
