"""Recommend each feature's status from the build-plan gates, using measured data only.

Inputs: docs/plan-v2/phase2_accuracy.json (score.py; customer footage only counts), an optional live-run report
saved from GET /api/accuracy/live-run (owner-reviewed alerts, >= 24 h), and an optional Playwright JSON report
(npx playwright test --reporter=json). Prints the recommendation and the reasons; --apply writes the status lines
in features.yaml, and only for features measured on customer footage.

Software features (sign-in, reports, ...) have no accuracy gate in the plan; they are listed but never changed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Optional

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from edge_core.accuracy import MIN_CONFIRMED, REAL_MIN_LIVE_HOURS, gate_status  # noqa: E402
from scripts.phase2.score import FEATURE_MEASURES  # noqa: E402

KEEP = {"DISABLED", "NOT_FEASIBLE"}


def e2e_results(report: Optional[dict[str, Any]]) -> dict[str, bool]:
    """Spec file -> passed (every test in it passed), from a Playwright JSON report."""
    out: dict[str, bool] = {}

    def walk(suite: dict[str, Any], file: Optional[str]) -> None:
        f = suite.get("file") or file
        for spec in suite.get("specs") or []:
            key = Path(spec.get("file") or f or "").name
            out[key] = out.get(key, True) and bool(spec.get("ok"))
        for child in suite.get("suites") or []:
            walk(child, f)

    for s in (report or {}).get("suites") or []:
        walk(s, None)
    return out


def feature_e2e_passed(feature: dict[str, Any], results: dict[str, bool]) -> bool:
    evidence = str(feature.get("test_evidence") or "")
    specs = [Path(p.strip()).name for p in evidence.split(",") if "e2e/" in p and p.strip().endswith(".js")]
    return bool(specs) and all(results.get(s) is True for s in specs)


def live_numbers(live: Optional[dict[str, Any]], event_types: Any) -> tuple[Optional[float], float]:
    """Worst false alerts per day among cameras ready for the gate, and the fewest hours online among them."""
    if not live:
        return None, 0.0
    worst, hours = None, []
    for cam in live.get("cameras") or []:
        if not cam.get("gate_ready"):
            continue
        types = cam.get("by_type") or {}
        wanted = types.keys() if event_types == "*" else [t for t in event_types if t in types]
        wrong = sum(types[t]["rated_wrong"] for t in wanted)
        fa = round(wrong / (cam["online_hours"] / 24.0), 2) if cam["online_hours"] > 0 else None
        if fa is not None:
            worst = fa if worst is None else max(worst, fa)
            hours.append(cam["online_hours"])
    return worst, (min(hours) if hours else 0.0)


def recommend(features: list[dict[str, Any]], accuracy: Optional[dict[str, Any]], live: Optional[dict[str, Any]],
              e2e: dict[str, bool]) -> list[dict[str, Any]]:
    customer = ((accuracy or {}).get("by_source") or {}).get("customer") or {}
    rows = []
    for f in features:
        fid, current = f["id"], f["status"]
        if current in KEEP:
            rows.append({"id": fid, "current": current, "recommended": current, "measured": False,
                         "reasons": [f"{current.lower()}: not gated"]})
            continue
        measure = FEATURE_MEASURES.get(fid)
        if not measure:
            why = ("picture-based feature with no footage measure in the Phase 2 tools yet (to define in Phase 3)"
                   if f.get("input_source") in ("detector", "frame", "tracker")
                   else "software feature: the plan has no accuracy gate for it (owner to decide a rule)")
            rows.append({"id": fid, "current": current, "recommended": current, "measured": False, "reasons": [why]})
            continue
        acc = (customer.get("features") or {}).get(fid) or {}
        fa, hours = live_numbers(live, measure["events"])
        g = gate_status(precision=acc.get("event_precision"), confirmed=int(acc.get("rated_events") or 0),
                        min_confirmed=MIN_CONFIRMED["events"], false_alerts_per_day=fa, live_hours=hours,
                        e2e_passed=feature_e2e_passed(f, e2e))
        status, reasons = g["status"], list(g["reasons"])
        if measure.get("counting") and status in ("REAL", "BETA"):
            c = acc.get("counting") or {}
            if (c.get("clips") or 0) < MIN_CONFIRMED["count_clips"]:
                reasons.append(f"counting checked on {c.get('clips') or 0} of {MIN_CONFIRMED['count_clips']} clips needed")
                status = "EXPERIMENTAL"
            elif status == "REAL":
                reasons.append("no agreed counting-error limit yet (owner to decide), so held at BETA")
                status = "BETA"
        measured = int(acc.get("rated_events") or 0) >= MIN_CONFIRMED["events"]
        rows.append({"id": fid, "current": current, "recommended": status, "measured": measured,
                     "precision": acc.get("event_precision"), "rated_events": acc.get("rated_events") or 0,
                     "false_alerts_per_day": fa, "live_hours": hours, "reasons": reasons})
    return rows


def set_status(text: str, fid: str, status: str) -> str:
    """Change one feature's status line in features.yaml, leaving comments and layout untouched."""
    m = re.search(rf"^\s*- id: {re.escape(fid)}\s*$", text, flags=re.M)
    if not m:
        raise ValueError(f"feature {fid} not found")
    nxt = re.search(r"^\s*- id: ", text[m.end():], flags=re.M)
    end = m.end() + (nxt.start() if nxt else len(text) - m.end())
    block, n = re.subn(r"^(\s*status:\s*)\S+", rf"\g<1>{status}", text[m.end():end], count=1, flags=re.M)
    if n != 1:
        raise ValueError(f"feature {fid} has no status line")
    return text[:m.end()] + block + text[end:]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--features", default=str(REPO / "features.yaml"))
    ap.add_argument("--accuracy", default=str(REPO / "docs" / "plan-v2" / "phase2_accuracy.json"))
    ap.add_argument("--live-run", help="JSON saved from GET /api/accuracy/live-run")
    ap.add_argument("--e2e", help="Playwright JSON report")
    ap.add_argument("--apply", action="store_true", help="write measured statuses into features.yaml")
    args = ap.parse_args(argv)

    fpath = Path(args.features)
    text = fpath.read_text(encoding="utf-8")
    features = yaml.safe_load(text)["features"]
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if p and Path(p).exists() else None  # noqa: E731
    rows = recommend(features, load(args.accuracy), load(args.live_run), e2e_results(load(args.e2e)))
    for r in rows:
        mark = "" if r["recommended"] == r["current"] else "  <- change"
        print(f"{r['id']:<32} {r['current']:<13} -> {r['recommended']:<13}{mark}")
        for reason in r["reasons"]:
            print(f"{'':<34}{reason}")
    if args.apply:
        changed = [r for r in rows if r["measured"] and r["recommended"] != r["current"]]
        for r in changed:
            text = set_status(text, r["id"], r["recommended"])
        if changed:
            fpath.write_text(text, encoding="utf-8")
        print(f"Applied {len(changed)} change(s) to {fpath.name} (only features measured on customer footage).")
    live_hours_needed = f"{REAL_MIN_LIVE_HOURS:.0f}"
    print(f"Gates: BETA needs >= {MIN_CONFIRMED['events']} rated events at >= 70% precision on customer footage; REAL also "
          f"needs >= 85%, <= 5 false alerts per camera per day over a reviewed {live_hours_needed} h live run, and a passing E2E test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
