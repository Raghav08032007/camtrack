"""Phase 0 truth gate: production code must not fabricate detections, metrics or money.

Scans backend/app, edge_core and edge-agent (production code) for patterns that
produced fake outputs before Phase 0. Synthetic data is allowed only under tests/.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROD_DIRS = [ROOT / "backend" / "app", ROOT / "edge_core", ROOT / "edge-agent"]

# Training scripts may legitimately seed shuffles for dataset splits; nothing in the
# serving path may draw random numbers.
RANDOM_ALLOWED: set[str] = set()

FORBIDDEN = {
    "random number generation": re.compile(r"\bnp\.random\b|\bnumpy\.random\b|^\s*import random\b|^\s*from random import|\brandom\.(random|randint|uniform|choice|gauss)\("),
    "simulate_* request flags": re.compile(r"""\.get\(\s*["']simulate_"""),
    "synthetic frame generators": re.compile(r"def (generate_simulated_\w+|generate_sample_\w+)\("),
    "test detector in production": re.compile(r"\bclass MockDetector\b|\bMockDetector\(\)"),
    "Ultralytics (AGPL)": re.compile(r"^\s*(import ultralytics|from ultralytics)", re.I),
    "invented rupee multiplier": re.compile(r"(rupee|_rs)\w*\s*=\s*[^#\n]*\*\s*(1500|450|250|180)\b"),
}


def _prod_files():
    for d in PROD_DIRS:
        for p in d.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            yield p


def test_production_code_has_no_fake_output_patterns():
    hits = []
    for path in _prod_files():
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for label, pat in FORBIDDEN.items():
                if label == "random number generation" and rel in RANDOM_ALLOWED:
                    continue
                if pat.search(line):
                    hits.append(f"{rel}:{lineno} [{label}] {line.strip()[:100]}")
    assert not hits, "Fake-output patterns found in production code:\n" + "\n".join(hits)


def test_production_code_never_imports_test_fixtures():
    pat = re.compile(r"^\s*(from|import)\s+tests(\.|\s|$)")
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in _prod_files()
        if any(pat.match(line) for line in path.read_text(encoding="utf-8").splitlines())
    ]
    assert not offenders, offenders


def test_onnx_models_are_real_weights_not_stubs():
    models = sorted((ROOT / "edge-agent" / "models").glob("*.onnx"))
    assert models, "no ONNX detector weights shipped"
    for m in models:
        assert m.stat().st_size > 1_000_000, f"{m.name} looks like a placeholder ({m.stat().st_size} bytes)"


def test_simulate_flags_are_rejected_outside_tests(client):
    """Even if someone re-adds a simulate_* branch, the production guard returns 403."""
    from backend.app import create_app
    from cryptography.fernet import Fernet

    app = create_app({
        "TESTING": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "JWT_SECRET_KEY": "truth-test-secret-key-at-least-32-bytes!!",
        "ENABLE_SCHEDULER": False,
        "RATE_LIMIT_ENABLED": False,
    })
    r = app.test_client().post("/api/cameras/1/queue-check", json={"simulate_queue": True})
    assert r.status_code == 403
    assert r.get_json()["reason_code"] == "SIMULATION_DISABLED"
