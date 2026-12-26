"""Phase 2 guard: screens must not show fixed text that looks like live status or a measurement, claim
features that features.yaml rules out, or fall back to reassuring numbers when there is no data.
Server code must not invent scores from event counts. (Phase 2 removed all of these; keep them out.)"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend" / "src"
SERVER_DIRS = [ROOT / "backend" / "app", ROOT / "edge_core"]

SCREEN_FORBIDDEN = {
    "fixed percentage in page text": re.compile(r">[^<{}]*\b\d+(\.\d+)?\s?%[^<{}]*<"),
    "100% shown when there is no data": re.compile(r"\?\?\s*100\s*\}\s*%"),
    "PASS shown when there is no data": re.compile(r"(\|\||\?\?)\s*[\"']PASS[\"']"),
    "end-to-end encryption claim (server holds the key)": re.compile(r"\bE2EE\b|End-to-End Encrypt"),
    "unverifiable module count": re.compile(r"\d+\+\s*AI\s*Modules", re.I),
    "scrolling status banner": re.compile(r"\b(LiveTickerBar|MarqueeTicker)\b"),
    "compliance certification claim": re.compile(r"\bISO\s*\d{4,5}\b"),
    "feature ruled out in features.yaml": re.compile(r"sweetheart|concealment", re.I),
    "always-online claim": re.compile(r"Edge AI Online|LIVE EDGE AI READY", re.I),
    "commission or payout promise with nothing behind it": re.compile(r"\d+\s?%\s*(recurring\s*)?(partner\s*)?commission", re.I),
    "a score shown as a percentage of a few checks": re.compile(r"Score:\s*\{[^}]*\}\s*%"),
}

SERVER_FORBIDDEN = {
    "score invented from event counts": re.compile(r"max\(0,\s*100\s*-\s*\w+\s*\*|min\(100,\s*\w+\s*\*\s*\d+\s*\+"),
    "100% compliance from no data": re.compile(r"[\"']\w*compliance\w*[\"']\s*:\s*100(\.0)?\b"),
    "check reported as passing without testing anything": re.compile(r"[\"']status[\"']\s*:\s*[\"']PASS[\"']\s*\}"),
    "percentage score made from a handful of checks": re.compile(r"pass_count\s*/\s*len\(checks\)"),
    "'all cameras online' said without counting cameras": re.compile(r"[\"']All cameras are online"),
}


def _scan(files, rules):
    hits = []
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for label, pat in rules.items():
                if pat.search(line):
                    hits.append(f"{rel}:{lineno} [{label}] {line.strip()[:110]}")
    return hits


def test_screens_show_no_fixed_status_measurements_or_ruled_out_features():
    files = [p for p in FRONTEND.rglob("*") if p.suffix in {".jsx", ".js"}]
    assert files, "frontend sources not found"
    hits = _scan(files, SCREEN_FORBIDDEN)
    assert not hits, "Screens show fixed status/measurements or ruled-out features:\n" + "\n".join(hits)


def test_server_code_does_not_invent_scores():
    files = [p for d in SERVER_DIRS for p in d.rglob("*.py") if "__pycache__" not in p.parts]
    hits = _scan(files, SERVER_FORBIDDEN)
    assert not hits, "Invented scores in server code:\n" + "\n".join(hits)


def test_ruled_out_training_classes_never_alert():
    from edge_core.vertical_training.annotation_schema import VERTICAL_SCHEMAS

    for vertical, schema in VERTICAL_SCHEMAS.items():
        for c in schema["classes"]:
            if c.get("not_feasible"):
                assert c["alert"] is False, f"{vertical}.{c['name']} is NOT_FEASIBLE but would alert"
    retail = {c["name"]: c for c in VERTICAL_SCHEMAS["retail"]["classes"]}
    for name in ("concealment_attempt", "shoplifting_suspected", "returns_fraud"):
        assert retail[name].get("not_feasible") and retail[name]["alert"] is False
