"""Tally Prime XML and Petpooja POS webhook parsers for Indian retail & restaurants."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any


def parse_tally_vouchers_xml(xml_text: str) -> list[dict[str, Any]]:
    """
    Parse Tally Prime Voucher XML export into normalized POS exception candidates.
    Flags Credit Note, Debit Note, Cancelled/Voided, or Cash-adjustment vouchers.
    """
    root = ET.fromstring(xml_text.strip())
    records: list[dict[str, Any]] = []
    for voucher in root.findall(".//VOUCHER"):
        vtype = (voucher.findtext("VOUCHERTYPENAME") or voucher.attrib.get("VCHTYPE") or "Sales").strip()
        is_cancelled = (voucher.findtext("ISCANCELLED") or "No").strip().lower() in ("yes", "true", "1")
        # The amount sits on the voucher's ledger lines in Tally exports, not directly on the voucher.
        amount_raw = (voucher.findtext("AMOUNT") or voucher.findtext(".//AMOUNT") or "0").replace(",", "").strip()
        try:
            amount = abs(float(amount_raw))
        except ValueError:
            amount = 0.0
        narration = (voucher.findtext("NARRATION") or "").strip()
        vnum = (voucher.findtext("VOUCHERNUMBER") or "").strip()
        vdate = (voucher.findtext("DATE") or "").strip()  # YYYYMMDD; Tally exports carry no time of day

        exc_type = None
        if is_cancelled:
            exc_type = "void"
        elif "credit" in vtype.lower() or "refund" in narration.lower():
            exc_type = "refund"
        elif "discount" in narration.lower() or "cash" in narration.lower():
            exc_type = "discount"

        if exc_type:
            records.append({
                "source": "tally_xml",
                "voucher_number": vnum,
                "voucher_type": vtype,
                "exception_type": exc_type,
                "amount": round(amount, 2),
                "narration": narration,
                "date": vdate,
            })
    return records


def parse_petpooja_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Normalize a Petpooja restaurant POS webhook payload into a POS exception if
    cancelled/voided, high discount (>=20%), or complimentary/no-bill drawer open.
    """
    order_id = str(payload.get("orderID") or payload.get("order_id") or "")
    status = str(payload.get("status") or "").strip().lower()
    total = float(payload.get("total") or 0.0)
    discount = float(payload.get("discount") or 0.0)
    reason = str(payload.get("reason") or payload.get("cancel_reason") or "").strip()

    exc_type = None
    if status in ("cancelled", "void", "voided"):
        exc_type = "void"
    elif total > 0 and (discount / total) >= 0.20:
        exc_type = "high_discount"
    elif status in ("complimentary", "no_sale"):
        exc_type = "no_sale_drawer"

    return {
        "source": "petpooja",
        "order_id": order_id,
        "status": status,
        "exception_type": exc_type,
        "amount": round(discount if exc_type == "high_discount" else total, 2),
        "reason": reason,
        "is_exception": exc_type is not None,
    }
