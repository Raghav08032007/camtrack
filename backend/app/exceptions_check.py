"""Phase 9: bill (POS) and gate checks for human review.

CamTrack never decides that anyone did anything wrong. It compares two records of the same moment, the
shop's own bill or gate register and what the counter or gate camera saw, and lists the moments where they
disagree so the owner can look at the footage. Every listed item says which rule listed it and shows the
numbers behind it. The owner marks each one "real problem" or "nothing wrong"; precision per rule comes only
from those marks.

What the cameras can tell us (from the edge agent's anonymous service-flow samples, one every ~10 s):
  * queue_depth: people waiting in the customer queue zone;
  * counter_zone_people: people inside the staff counter zone (None when no counter zone is drawn);
  * service_journey events: one per tracked customer, with how long they were seen.
At the gate: vehicle_gate_entry events (one per tracked vehicle entering the gate zone). No plates are read.
"""

from __future__ import annotations

import bisect
import csv
import io
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.accuracy_routes import status_segments
from backend.app.models import Camera, CameraStatusChange, Event, Zone
from edge_core.plates import check_format, plate_distance

POS_TYPES = ("sale", "void", "refund", "discount", "no_sale")
REVIEW_TYPES = {"void", "refund", "discount", "no_sale"}  # POS exceptions kept even when the video explains them

RULES = {
    "refund_no_customer": "Cancelled bill or refund with no customer seen at the counter",
    "drawer_no_customer": "Cash drawer opened without a sale and no customer seen",
    "bill_counter_empty": "Bill recorded while nobody was seen behind the counter",
    "large_discount": "Large discount",
    "vehicle_not_in_register": "Vehicle seen at the gate but not in the gate register",
    "register_without_vehicle": "Gate register entry but no vehicle seen at the gate",
    "register_plate_differs": "Register plate and the plate read at the gate do not match",
}
POS_RULE_ORDER = ("refund_no_customer", "drawer_no_customer", "bill_counter_empty", "large_discount")

DEFAULT_WINDOW_SECONDS = 120  # either side of the bill time
DEFAULT_DISCOUNT_PCT = 20.0
DEFAULT_GATE_TOLERANCE_SECONDS = 300  # register times are written by hand
DEFAULT_GATE_MERGE_SECONDS = 60  # one vehicle can be tracked as two when it stops in the gate
JOURNEY_LOOKAHEAD = timedelta(minutes=30)  # a customer's journey event is written when they leave

# Header names seen in common Indian POS and billing exports, compared without spaces or punctuation.
HEADER_ALIASES = {
    "ref": ("receiptid", "billno", "billnumber", "invoiceno", "invoicenumber", "orderid", "orderno",
            "vouchernumber", "voucherno", "externalref", "bill", "receiptno", "receipt"),
    "when": ("occurredat", "datetime", "timestamp", "billtime", "billdatetime", "createdat", "invoicedatetime",
             "orderdatetime", "transactiontime"),
    "date": ("date", "billdate", "invoicedate", "orderdate", "transactiondate"),
    "time": ("time", "invoicetime", "ordertime"),
    "type": ("exceptiontype", "type", "transactiontype", "txntype", "status", "billtype", "eventkind", "kind",
             "billstatus", "orderstatus"),
    "amount": ("amountrupees", "amount", "total", "netamount", "billamount", "grandtotal", "value", "nettotal",
               "billtotal"),
    "discount": ("discount", "discountamount", "disc", "discountrs"),
    "discount_pct": ("discountpct", "discountpercent", "discountpercentage"),
}
TYPE_WORDS = (  # checked in order; the first match wins
    ("no_sale", ("nosale", "drawer")),
    ("refund", ("refund", "return", "creditnote", "salesreturn")),
    ("void", ("void", "cancel", "deleted", "reversed")),
    ("discount", ("discount", "complimentary")),
    ("sale", ("sale", "bill", "invoice", "paid", "settled", "completed", "success", "printed")),
)
LOCAL_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d-%m-%Y %I:%M %p", "%d/%m/%Y %I:%M:%S %p", "%d-%b-%Y %H:%M",
    "%d-%b-%Y %H:%M:%S", "%d-%b-%Y %I:%M %p", "%d %b %Y %H:%M", "%d %b %Y %I:%M %p", "%d.%m.%Y %H:%M",
    "%d.%m.%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
)


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def site_zone(tz_name: Optional[str]) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or "Asia/Kolkata")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Kolkata")


def parse_when(text: str, tz: ZoneInfo) -> Optional[datetime]:
    """A bill time as naive UTC. Times without a zone are the shop's local time; dates are day-first (Indian)."""
    s = str(text or "").strip()
    if not s:
        return None
    iso = s.replace("Z", "+00:00") if s.endswith("Z") else s
    try:
        dt = datetime.fromisoformat(iso)
        if "T" not in iso and " " not in iso:  # a date with no time of day cannot be matched to video
            return None
    except ValueError:
        dt = None
        for fmt in LOCAL_FORMATS:  # strptime matches month names and AM/PM in any case
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _money(text: Any) -> Optional[float]:
    s = re.sub(r"[^0-9.\-]", "", str(text or "").replace(",", ""))
    if s in ("", "-", ".", "-."):
        return None
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def pos_type(text: Any) -> Optional[str]:
    w = _norm(text)
    if not w:
        return None
    for kind, words in TYPE_WORDS:
        if any(word in w for word in words):
            return kind
    return w if w in POS_TYPES else None


def _when(raw: dict[str, Any], cols: dict[str, str], tz: ZoneInfo) -> tuple[str, Optional[datetime]]:
    """The row's date and time: one date-time column, or a date column plus a time column. A "time" column that
    holds only a time of day (for example "Bill Time" next to "Bill Date") is joined to the date column."""
    if "when" in cols:
        text = str(raw.get(cols["when"]) or "").strip()
        when = parse_when(text, tz)
        if when is not None or "date" not in cols:
            return text, when
        clock = text
    else:
        clock = str(raw.get(cols.get("time", ""), "") or "").strip()
    text = f"{str(raw.get(cols.get('date', ''), '') or '').strip()} {clock}".strip()
    return text, parse_when(text, tz)


def _columns(fieldnames: list[str], mapping: Optional[dict[str, str]]) -> dict[str, str]:
    """Which CSV column holds which field. An explicit mapping (field -> header) wins over the aliases."""
    by_norm = {_norm(h): h for h in fieldnames if h is not None}
    cols: dict[str, str] = {}
    for field, header in (mapping or {}).items():
        if field in HEADER_ALIASES and _norm(header) in by_norm:
            cols[field] = by_norm[_norm(header)]
    for field, aliases in HEADER_ALIASES.items():
        if field in cols:
            continue
        for a in aliases:
            if a in by_norm and by_norm[a] not in cols.values():
                cols[field] = by_norm[a]
                break
    return cols


def parse_pos_csv(text: str, tz: ZoneInfo, mapping: Optional[dict[str, str]] = None,
                  clock_offset_seconds: float = 0.0) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """Rows from a POS export. A row that cannot be read is reported with its line number, never guessed.

    clock_offset_seconds: how far the POS clock is ahead of real time (positive = POS clock fast).
    """
    reader = csv.DictReader(io.StringIO(str(text or "").lstrip("\ufeff").strip()))
    cols = _columns(list(reader.fieldnames or []), mapping)
    rows, errors = [], []
    if "when" not in cols and not ("date" in cols and "time" in cols):
        return [], [{"line": 1, "error": "No date-and-time column found. Name one column 'Bill time' or give "
                                         "separate 'Date' and 'Time' columns."}], cols
    if "type" not in cols:
        return [], [{"line": 1, "error": "No bill type column found (for example 'Type' with Sale, Void, "
                                         "Refund, Discount or No sale)."}], cols
    offset = timedelta(seconds=float(clock_offset_seconds or 0))
    for i, raw in enumerate(reader, start=2):
        if not any(str(v or "").strip() for v in raw.values()):
            continue
        when_text, when = _when(raw, cols, tz)
        if when is None:
            errors.append({"line": i, "error": f"Could not read the date and time '{str(when_text).strip()[:40]}'."})
            continue
        kind = pos_type(raw.get(cols["type"]))
        if kind is None:
            errors.append({"line": i, "error": f"Unknown bill type '{str(raw.get(cols['type']) or '').strip()[:30]}'."})
            continue
        amount = _money(raw.get(cols["amount"])) if "amount" in cols else None
        discount = _money(raw.get(cols["discount"])) if "discount" in cols else None
        pct = _money(raw.get(cols["discount_pct"])) if "discount_pct" in cols else None
        if pct is None and discount and amount is not None and amount + discount > 0:
            pct = round(discount / (amount + discount) * 100.0, 1)  # amount is the bill after discount
        rows.append({"line": i, "ref": str(raw.get(cols["ref"]) or "").strip()[:64] if "ref" in cols else "",
                     "type": kind, "amount": amount, "discount": discount, "discount_pct": pct,
                     "local_time": str(when_text).strip()[:40], "occurred_at": when - offset})
    return rows, errors, cols


def _site_cameras(org_id: int, site_id: int, zone_types: tuple[str, ...]) -> list[Camera]:
    cams = Camera.query.filter_by(organization_id=org_id, site_id=site_id).order_by(Camera.id).all()
    ids = {z.camera_id for z in Zone.query.filter(Zone.organization_id == org_id,
                                                  Zone.camera_id.in_([c.id for c in cams] or [-1]),
                                                  Zone.type.in_(zone_types)).all()}
    return [c for c in cams if c.id in ids]


def counter_cameras(org_id: int, site_id: int) -> list[Camera]:
    return _site_cameras(org_id, site_id, ("queue", "service", "counter"))


def gate_cameras(org_id: int, site_id: int) -> list[Camera]:
    return _site_cameras(org_id, site_id, ("gate",))


def video_context(org_id: int, cams: list[Camera], when: datetime, window_s: float) -> dict[str, Any]:
    """What the counter cameras saw in [when - window, when + window]."""
    ids = [c.id for c in cams] or [-1]
    start, end = when - timedelta(seconds=window_s), when + timedelta(seconds=window_s)
    samples = (Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_(ids),
                                  Event.type == "service_observation", Event.occurred_at >= start,
                                  Event.occurred_at <= end).all())
    journeys = (Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_(ids),
                                   Event.type == "service_journey", Event.occurred_at >= start,
                                   Event.occurred_at <= end + JOURNEY_LOOKAHEAD).all())
    overlapping = 0
    for j in journeys:
        seen = float((j.meta_json or {}).get("observed_duration_seconds") or 0)
        if j.occurred_at - timedelta(seconds=seen) <= end and j.occurred_at >= start:
            overlapping += 1
    counter_vals = [(e.meta_json or {}).get("counter_zone_people") for e in samples]
    known = [int(v) for v in counter_vals if isinstance(v, (int, float))]
    waiting = sum(1 for e in samples if int((e.meta_json or {}).get("queue_depth") or 0) > 0)
    footage = (Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_(ids),
                                  Event.occurred_at >= start, Event.occurred_at <= end,
                                  (Event.clip_path.isnot(None)) | (Event.snapshot_path.isnot(None)))
               .order_by(Event.occurred_at).all())
    nearest = min(footage, key=lambda e: abs((e.occurred_at - when).total_seconds()), default=None)
    return {
        "window_seconds": int(window_s),
        "window_start": start.isoformat() + "Z", "window_end": end.isoformat() + "Z",
        "cameras": [c.name for c in cams],
        "samples": len(samples),
        "counter_zone_set_up": bool(known),
        "samples_with_staff": sum(1 for v in known if v > 0),
        "samples_counter_empty": sum(1 for v in known if v == 0),
        "samples_with_customer_waiting": waiting,
        "customer_journeys": overlapping,
        "customer_seen": waiting > 0 or overlapping > 0,
        "nearest_footage_event_id": nearest.id if nearest else None,
    }


def classify_pos(row: dict[str, Any], ctx: dict[str, Any], discount_pct: float) -> dict[str, Any]:
    """Which rules list this bill, and the plain reasons, each citing the camera numbers behind it."""
    matched, reasons = [], []
    have_video = ctx["samples"] > 0
    span = f"in the {ctx['window_seconds'] * 2 // 60} minutes around the bill time"
    if have_video and row["type"] in ("void", "refund") and not ctx["customer_seen"]:
        matched.append("refund_no_customer")
        reasons.append(f"No customer was seen at the counter {span} ({ctx['samples']} camera checks).")
    if have_video and row["type"] == "no_sale" and not ctx["customer_seen"]:
        matched.append("drawer_no_customer")
        reasons.append(f"No customer was seen at the counter {span} ({ctx['samples']} camera checks).")
    if have_video and ctx["counter_zone_set_up"] and ctx["samples_with_staff"] == 0:
        matched.append("bill_counter_empty")
        reasons.append(f"Nobody was seen behind the counter {span} "
                       f"({ctx['samples_counter_empty']} of {ctx['samples']} camera checks showed it empty).")
    pct = row.get("discount_pct")
    if pct is not None and pct >= discount_pct:
        matched.append("large_discount")
        reasons.append(f"Discount of {pct:g}% (your limit is {discount_pct:g}%).")
    rule = next((r for r in POS_RULE_ORDER if r in matched), None)
    state = "flagged" if rule else ("explained" if have_video else "no_video")
    if state == "explained":
        reasons.append(f"The camera saw {'a customer' if ctx['customer_seen'] else 'the counter staffed'} "
                       f"{span}, so it is not listed for a look.")
    elif state == "no_video":
        reasons.append("No camera checks were found for this time, so it could not be checked against video.")
    return {"flag_rule": rule, "check_state": state, "rules_matched": matched, "reasons": reasons}


def _watching(cam: Camera, changes: list[CameraStatusChange], when: datetime) -> Optional[bool]:
    """Was this camera online at `when`? None = unknown."""
    segs = status_segments([c for c in changes if c.camera_id == cam.id], cam.status, cam.created_at,
                           when, when + timedelta(seconds=1))
    if not segs or segs[0][2] is None:
        return None
    return segs[0][2] == "online"


def vehicle_visits(org_id: int, cams: list[Camera], start: datetime, end: datetime,
                   merge_s: float) -> list[dict[str, Any]]:
    """Gate-camera vehicle sightings, with sightings on one camera closer than merge_s joined into one visit."""
    evs = (Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_([c.id for c in cams] or [-1]),
                              Event.type == "vehicle_gate_entry", Event.occurred_at >= start,
                              Event.occurred_at <= end).order_by(Event.camera_id, Event.occurred_at).all())
    visits: list[dict[str, Any]] = []
    for e in evs:
        last = visits[-1] if visits else None
        plate = (e.meta_json or {}).get("plate_norm")  # set only when plate reading is on and a plate was read
        if last and last["camera_id"] == e.camera_id and (e.occurred_at - last["last"]).total_seconds() <= merge_s \
                and not (plate and last["plate"] and plate_distance(plate, last["plate"]) > 1.0):
            last["last"] = e.occurred_at
            last["sightings"] += 1
            last["plate"] = last["plate"] or plate
            continue
        visits.append({"camera_id": e.camera_id, "first": e.occurred_at, "last": e.occurred_at, "sightings": 1,
                       "event_id": e.id, "label": (e.meta_json or {}).get("label"), "plate": plate})
    visits.sort(key=lambda v: v["first"])
    return visits


def reconcile_gate(org_id: int, cams: list[Camera], entries: list[Any], start: datetime, end: datetime,
                   tolerance_s: float, merge_s: float) -> dict[str, Any]:
    """Pair register lines with camera visits one-to-one by nearest time within the tolerance.

    Direction is not compared: the gate zone sees a vehicle enter the zone, not which way it went through.
    """
    tol = timedelta(seconds=tolerance_s)
    visits = vehicle_visits(org_id, cams, start - tol, end + tol, merge_s)
    changes = (CameraStatusChange.query.filter(CameraStatusChange.organization_id == org_id,
                                               CameraStatusChange.camera_id.in_([c.id for c in cams] or [-1]))
               .order_by(CameraStatusChange.id).all())
    used_e, used_v, matched = set(), set(), []
    # 1. Same plate on both sides (register and plate reader), within 3x the time tolerance: hand-written times drift.
    plate_pairs = sorted(((plate_distance(e.vehicle, v["plate"]), abs((v["first"] - e.occurred_at).total_seconds()),
                           ei, vi)
                          for ei, e in enumerate(entries) for vi, v in enumerate(visits)
                          if v["plate"] and check_format(e.vehicle)["valid"]
                          and abs((v["first"] - e.occurred_at).total_seconds()) <= 3 * tolerance_s
                          and plate_distance(e.vehicle, v["plate"]) <= 1.0))
    for _, gap, ei, vi in plate_pairs:
        if ei in used_e or vi in used_v:
            continue
        used_e.add(ei)
        used_v.add(vi)
        matched.append((ei, vi, gap, "plate"))
    # 2. Everything else by nearest time.
    pairs = sorted(((abs((v["first"] - e.occurred_at).total_seconds()), ei, vi)
                    for ei, e in enumerate(entries) for vi, v in enumerate(visits)
                    if abs((v["first"] - e.occurred_at).total_seconds()) <= tolerance_s))
    for gap, ei, vi in pairs:
        if ei in used_e or vi in used_v:
            continue
        used_e.add(ei)
        used_v.add(vi)
        matched.append((ei, vi, gap, "time"))
    by_id = {c.id: c for c in cams}
    items: list[dict[str, Any]] = []
    for ei, vi, gap, how in matched:
        e, v = entries[ei], visits[vi]
        if how == "time" and v["plate"] and check_format(e.vehicle)["valid"] \
                and plate_distance(e.vehicle, v["plate"]) > 1.0:
            cam = by_id.get(v["camera_id"])
            items.append({"rule": "register_plate_differs", "check_state": "flagged", "occurred_at": e.occurred_at,
                          "entry_id": e.id, "vehicle": e.vehicle or "", "event_id": v["event_id"],
                          "camera_id": v["camera_id"], "cameras": [cam.name] if cam else [], "plate_read": v["plate"],
                          "reasons": [f"The register says {check_format(e.vehicle)['display']}, but the plate read "
                                      f"{int(gap // 60)} min {int(gap % 60)} s away was "
                                      f"{check_format(v['plate'])['display']}. Plate reads can be wrong: check the "
                                      f"footage."]})
    for ei, e in enumerate(entries):
        if ei in used_e:
            continue
        seen = [_watching(c, changes, e.occurred_at) for c in cams]
        state = "flagged" if any(s is True for s in seen) else "no_video"
        reason = (f"No vehicle was seen at the gate within {int(tolerance_s // 60)} minutes of this register entry."
                  if state == "flagged" else
                  "The gate camera was not confirmed online at this time, so it could not be checked.")
        items.append({"rule": "register_without_vehicle" if state == "flagged" else None, "check_state": state,
                      "occurred_at": e.occurred_at, "entry_id": e.id, "vehicle": e.vehicle or "",
                      "event_id": None, "camera_id": cams[0].id if cams else None, "reasons": [reason],
                      "cameras": [c.name for c in cams]})
    for vi, v in enumerate(visits):
        if vi in used_v or not (start <= v["first"] <= end):
            continue
        cam = by_id.get(v["camera_id"])
        items.append({"rule": "vehicle_not_in_register", "check_state": "flagged", "occurred_at": v["first"],
                      "entry_id": None, "vehicle": "", "event_id": v["event_id"], "camera_id": v["camera_id"],
                      "sightings": v["sightings"], "cameras": [cam.name] if cam else [],
                      "reasons": [f"{cam.name if cam else 'The gate camera'} saw a vehicle "
                                  f"({v['sightings']} sighting{'s' if v['sightings'] != 1 else ''}) with no register "
                                  f"entry within {int(tolerance_s // 60)} minutes."]})
    items.sort(key=lambda x: x["occurred_at"])
    return {"register_entries": len(entries), "camera_visits": sum(1 for v in visits if start <= v["first"] <= end),
            "matched": len(matched), "matched_by_plate": sum(1 for m in matched if m[3] == "plate"), "items": items,
            "median_gap_seconds": sorted(m[2] for m in matched)[len(matched) // 2] if matched else None}


def precision_by_rule(items: list[Any]) -> dict[str, dict[str, Any]]:
    """From the owner's marks only: real problem / (real problem + nothing wrong), per rule."""
    out: dict[str, dict[str, Any]] = {}
    for rule in RULES:
        mine = [i for i in items if i.flag_rule == rule]
        real = sum(1 for i in mine if i.review_status == "confirmed")
        fine = sum(1 for i in mine if i.review_status == "dismissed")
        out[rule] = {"label": RULES[rule], "listed": len(mine), "real_problem": real, "nothing_wrong": fine,
                     "not_reviewed": len(mine) - real - fine,
                     "precision": round(real / (real + fine), 4) if real + fine else None}
    return out


GATE_ALIASES = {
    "when": ("occurredat", "datetime", "timestamp", "time_in", "intime", "entrytime", "gatetime", "createdat"),
    "date": ("date", "entrydate"),
    "time": ("time", "timeinout"),
    "direction": ("direction", "inout", "type", "movement", "entryexit"),
    "vehicle": ("vehicle", "vehicleno", "vehiclenumber", "truckno", "trucknumber", "regno", "registrationno",
                "plate", "lorryno"),
    "note": ("note", "notes", "purpose", "party", "remarks", "supplier", "material"),
}


def parse_gate_csv(text: str, tz: ZoneInfo) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Lines of a gate register export. Unreadable lines are reported with their line number."""
    reader = csv.DictReader(io.StringIO(str(text or "").lstrip("\ufeff").strip()))
    by_norm = {_norm(h): h for h in (reader.fieldnames or []) if h is not None}
    cols = {f: next((by_norm[_norm(a)] for a in al if _norm(a) in by_norm), None) for f, al in GATE_ALIASES.items()}
    if not cols["when"] and not (cols["date"] and cols["time"]):
        return [], [{"line": 1, "error": "No date-and-time column found (for example 'Time in', or 'Date' and 'Time')."}]
    rows, errors = [], []
    for i, raw in enumerate(reader, start=2):
        if not any(str(v or "").strip() for v in raw.values()):
            continue
        when_text, when = _when(raw, {k: v for k, v in cols.items() if v}, tz)
        if when is None:
            errors.append({"line": i, "error": f"Could not read the date and time '{str(when_text).strip()[:40]}'."})
            continue
        d = _norm(raw.get(cols["direction"])) if cols["direction"] else ""
        direction = "out" if d in ("out", "exit", "outward", "o") else "in"
        rows.append({"line": i, "occurred_at": when, "direction": direction,
                     "vehicle": str(raw.get(cols["vehicle"]) or "").strip()[:40] if cols["vehicle"] else "",
                     "note": str(raw.get(cols["note"]) or "").strip()[:120] if cols["note"] else ""})
    return rows, errors


CLOCK_STEP_SECONDS = 30
CLOCK_RANGE_SECONDS = 600
CLOCK_MIN_SALES = 20


def clock_check(org_id: int, cams: list[Camera], rows: list[dict[str, Any]], window_s: float) -> dict[str, Any]:
    """Is the POS clock off? For each candidate offset, the share of ordinary sales with a customer seen at the
    counter within the window. Most sales have a customer, so the best offset is the likeliest clock error.
    Measured on the shop's own bills; not used unless the owner applies it."""
    sales = sorted(r["occurred_at"] for r in rows if r["type"] == "sale")[:2000]
    out: dict[str, Any] = {"sales_considered": len(sales), "step_seconds": CLOCK_STEP_SECONDS,
                           "best_offset_seconds": None, "share_at_best": None, "share_at_zero": None,
                           "enough_data": False}
    if len(sales) < CLOCK_MIN_SALES or not cams:
        return out
    pad = timedelta(seconds=CLOCK_RANGE_SECONDS + window_s)
    ids = [c.id for c in cams]
    start, end = sales[0] - pad, sales[-1] + pad
    waiting = sorted(e.occurred_at for e in Event.query.filter(
        Event.organization_id == org_id, Event.camera_id.in_(ids), Event.type == "service_observation",
        Event.occurred_at >= start, Event.occurred_at <= end).all()
        if int((e.meta_json or {}).get("queue_depth") or 0) > 0)
    spans = []
    for j in Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_(ids),
                                Event.type == "service_journey", Event.occurred_at >= start,
                                Event.occurred_at <= end + JOURNEY_LOOKAHEAD).all():
        seen = float((j.meta_json or {}).get("observed_duration_seconds") or 0)
        spans.append((j.occurred_at - timedelta(seconds=seen), j.occurred_at))
    if not waiting and not spans:
        return out
    w = timedelta(seconds=window_s)

    def share(offset_s: int) -> float:
        hit = 0
        for t in sales:
            real = t - timedelta(seconds=offset_s)
            i = bisect.bisect_left(waiting, real - w)
            if (i < len(waiting) and waiting[i] <= real + w) or any(a <= real + w and b >= real - w for a, b in spans):
                hit += 1
        return hit / len(sales)

    scores = {o: share(o) for o in range(-CLOCK_RANGE_SECONDS, CLOCK_RANGE_SECONDS + 1, CLOCK_STEP_SECONDS)}
    top = max(scores.values())
    tied = sorted(o for o, v in scores.items() if abs(v - top) < 1e-9)
    best = tied[len(tied) // 2]  # the window makes a plateau of equal scores; its middle is the likeliest offset
    out.update({"best_offset_seconds": best, "share_at_best": round(scores[best], 4),
                "share_at_zero": round(scores[0], 4), "enough_data": True})
    return out
