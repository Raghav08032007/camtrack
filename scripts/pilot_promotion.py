"""Phase 13: combine pilot shops' reports and propose each feature's status.

Usage:
    python scripts/pilot_promotion.py REPORT.json [REPORT.json ...] [--out-md FILE] [--out-json FILE]
    python scripts/pilot_promotion.py local/pilots/            # every *.json in a folder

Each REPORT.json is a shop's download from Settings -> Pilot (/api/pilot/report). Reports that fail their checksum,
use another schema, or repeat a shop code are refused and listed. Rules: edge_core/pilot.py.

This script never edits features.yaml. It writes a proposal; a person reviews it and changes the statuses.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from backend.app.metric_catalogue import METRICS  # noqa: E402
from edge_core.accuracy import NOTICE_TYPES  # noqa: E402
from edge_core.pilot import (  # noqa: E402
    PILOT_MIN_DAYS,
    PILOT_MIN_RATED_SHARE,
    PILOT_MIN_SHOPS,
    decide,
    feedback_summary,
    validate_report,
)

ALERT_FEATURES = {m["feature"] for m in METRICS if m["id"] not in NOTICE_TYPES}


def load_reports(paths: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    files: list[Path] = []
    for p in paths:
        path = Path(p)
        files.extend(sorted(path.glob("*.json")) if path.is_dir() else [path])
    reports, refused, seen = [], [], set()
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            refused.append(f"{f.name}: cannot read ({exc.__class__.__name__})")
            continue
        problems = validate_report(data)
        if problems:
            refused.append(f"{f.name}: {'; '.join(problems)}")
            continue
        if data["shop_code"] in seen:
            refused.append(f"{f.name}: shop {data['shop_code']} already given in another file")
            continue
        seen.add(data["shop_code"])
        reports.append(data)
    return reports, refused


def e2e_checker(root: Path):
    def has_e2e(feature: dict[str, Any]) -> bool:
        paths = [p.strip() for p in str(feature.get("test_evidence") or "").split(",")]
        return any("e2e" in p and p.endswith(".spec.js") and (root / p).is_file() for p in paths)
    return has_e2e


def pct(x: Any) -> str:
    return "–" if x is None else f"{x:.1%}"


def render_markdown(decisions: list[dict[str, Any]], reports: list[dict[str, Any]], refused: list[str]) -> str:
    out = ["# Pilot promotion proposal", "",
           f"Rules: at least {PILOT_MIN_SHOPS} shops, each with a pilot of at least {PILOT_MIN_DAYS} days in which at "
           f"least {PILOT_MIN_RATED_SHARE:.0%} of the feature's alerts were rated; then the plan's gates (REAL: precision "
           "≥ 85% over ≥ 50 rated alerts, no camera above 5 false alerts per day, a passing end-to-end test; BETA: "
           "precision ≥ 70%). Fire/smoke and fall stay EXPERIMENTAL. This is a proposal: features.yaml is unchanged.",
           "", "## Shops", "", "| Shop | Business | Cameras | Pilot days | Ended | Check-ins |", "|---|---|--:|--:|---|--:|"]
    for r in reports:
        p = r.get("pilot") or {}
        out.append(f"| {r['shop_code']} | {r.get('business_type', '–')} | {r.get('cameras', '–')} | "
                   f"{p.get('window_days', '–')} | {'yes' if p.get('ended_at') else 'no (still running)'} | "
                   f"{len(r.get('checkins') or [])} |")
    if not reports:
        out.append("| (no usable reports) | | | | | |")
    if refused:
        out += ["", "Refused files:", ""] + [f"- {x}" for x in refused]

    out += ["", "## Decisions: features that raise alerts", "",
            "| Feature | Now | Proposed | Decision | Shops counted | Rated alerts | Precision (95% range) | "
            "Precision if unrated were wrong | Worst camera false alerts/day | Why |",
            "|---|---|---|---|--:|--:|---|---|--:|---|"]
    for d in decisions:
        if d["kind"] != "alerts":
            continue
        ci = d["precision_95ci"]
        rng = f"{pct(d['precision'])} ({pct(ci[0])}–{pct(ci[1])})" if ci else "–"
        fa = "–" if d["worst_camera_false_alerts_per_day"] is None else f"{d['worst_camera_false_alerts_per_day']:g}"
        why = "; ".join(d["reasons"] + d["notes"] + [f"warning: {w}" for w in d["warnings"]]) or "meets the gate"
        out.append(f"| {d['feature_id']} | {d['current_status']} | {d['proposed_status']} | **{d['decision']}** | "
                   f"{d['shops_counted']} of {d['shops_with_data']} | {d['rated_alerts']} | {rng} | "
                   f"{pct(d['precision_if_unrated_wrong'])} | {fa} | {why} |")

    out += ["", "## Features that raise no alerts (owner decides)", "", "| Feature | Now | Shops using it | Days used per shop |",
            "|---|---|--:|---|"]
    for d in decisions:
        if d["kind"] == "usage":
            days = ", ".join(f"{u['shop_code']} {u['days_used']}/{u['window_days']:g}" for u in d["usage"]) or "–"
            out.append(f"| {d['feature_id']} | {d['current_status']} | {d['shops_using']} | {days} |")

    out += ["", "## Per shop: alerts by feature", "", "| Shop | Feature | Alerts | Rated | Precision | Counted |",
            "|---|---|--:|--:|---|---|"]
    for d in decisions:
        for s in d.get("shops") or []:
            out.append(f"| {s['shop_code']} | {d['feature_id']} | {s['alerts']} | {s['rated_correct'] + s['rated_wrong']} | "
                       f"{pct(s['precision'])} | {'yes' if s['counted'] else 'no: ' + '; '.join(s['not_counted_because'])} |")
    unmapped = sorted({k for r in reports for k in (r.get("features") or {}) if k.startswith("unmapped:")})
    if unmapped:
        out += ["", "Alert types with no feature in the metric catalogue (not decided): " + ", ".join(unmapped)]

    out += ["", "## Setup, delivery, uptime and use", "",
            "| Shop | Sign-up → first camera online (min) | First camera added → online (min) | Camera online share | "
            "Active logins | Days with use | Sign-ins |", "|---|--:|--:|---|--:|--:|--:|"]
    for r in reports:
        s, u = r.get("setup") or {}, r.get("usage") or {}
        out.append(f"| {r['shop_code']} | {s.get('signup_to_first_camera_online_min', '–')} | "
                   f"{s.get('first_camera_added_to_online_min', '–')} | {pct((r.get('uptime') or {}).get('online_share'))} | "
                   f"{u.get('active_logins', '–')} | {u.get('days_with_any_use', '–')} | {u.get('sign_ins', '–')} |")
    out += ["", "| Shop | Channel | Sent | Failed | Held back | Delivery p50 (s) | p95 (s) |", "|---|---|--:|--:|--:|--:|--:|"]
    for r in reports:
        for ch, v in sorted((r.get("delivery") or {}).items()):
            out.append(f"| {r['shop_code']} | {ch} | {v.get('sent')} | {v.get('failed')} | {v.get('suppressed')} | "
                       f"{v.get('latency_s_p50', '–')} | {v.get('latency_s_p95', '–')} |")

    fb = feedback_summary(reports)
    out += ["", "## Owner answers", "",
            f"- Check-ins: {fb['checkins']}; usefulness mean {fb['usefulness_mean'] if fb['usefulness_mean'] is not None else '–'} "
            f"(1–5 counts: {fb['usefulness_counts']})",
            f"- Would pay (all answers): yes {fb['would_pay']['yes']}, maybe {fb['would_pay']['maybe']}, no {fb['would_pay']['no']}",
            f"- Latest answer per shop: {fb['latest_would_pay_by_shop'] or '–'}",
            f"- Monthly prices typed by owners: {fb['prices_typed']}"
            + (f"; median ₹{fb['price_median_inr']:g}, range ₹{fb['price_range_inr'][0]}–₹{fb['price_range_inr'][1]}"
               if fb["prices_typed"] else ""),
            "", "Numbers come only from the reports above. Precision counts rated alerts only; the 95% range is a "
            "Wilson interval."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reports", nargs="+", help="pilot report files or folders of them")
    ap.add_argument("--features", default=str(ROOT / "features.yaml"))
    ap.add_argument("--out-md", help="write the proposal as Markdown here")
    ap.add_argument("--out-json", help="write the decisions as JSON here")
    args = ap.parse_args(argv)

    reports, refused = load_reports(args.reports)
    features = (yaml.safe_load(Path(args.features).read_text(encoding="utf-8")) or {}).get("features") or []
    decisions = decide(features, reports, ALERT_FEATURES, e2e_checker(ROOT))
    md = render_markdown(decisions, reports, refused)
    if args.out_md:
        Path(args.out_md).write_text(md, encoding="utf-8")
    if args.out_json:
        Path(args.out_json).write_text(json.dumps({"reports": [r["shop_code"] for r in reports], "refused": refused,
                                                   "decisions": decisions, "feedback": feedback_summary(reports)},
                                                  indent=1, ensure_ascii=False), encoding="utf-8")
    counts: dict[str, int] = {}
    for d in decisions:
        counts[d["decision"]] = counts.get(d["decision"], 0) + 1
    print(f"{len(reports)} report(s) used, {len(refused)} refused. Decisions: "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for line in refused:
        print("  refused:", line)
    if not args.out_md:
        sys.stdout.write(md)
    return 0 if reports else 1


if __name__ == "__main__":
    raise SystemExit(main())
