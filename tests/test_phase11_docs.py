"""Phase 11: the code and field lists in docs/API.md are what CamTrack really does.

The signature-check snippets are cut out of the document and run against CamTrack's own signer (Python in-process,
Node in a subprocess) on good, changed, old, wrong-secret and malformed messages, and the documented event fields
are compared with what the API returns.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from backend.app import webhooks
from backend.app.public_api import public_event

DOC = (Path(__file__).resolve().parents[1] / "docs" / "API.md").read_text(encoding="utf-8")
SECRET = "whsec_" + "k" * 43
BODY = json.dumps({"id": "whd_1", "type": "event.created", "data": {"label": "Someone in a watched area ₹"}},
                  ensure_ascii=False).encode("utf-8")


def _block(lang: str, contains: str) -> str:
    for code in re.findall(rf"```{lang}\n(.*?)```", DOC, flags=re.S):
        if contains in code:
            return code
    raise AssertionError(f"no {lang} block containing {contains!r} in docs/API.md")


def _cases(now: int) -> list[tuple[str, bytes, str, bool]]:
    good = webhooks.sign(SECRET, BODY, now)
    return [
        ("good", BODY, good, True),
        ("one minute old", BODY, webhooks.sign(SECRET, BODY, now - 60), True),
        ("body changed", BODY.replace(b"watched", b"watchet"), good, False),
        ("ten minutes old", BODY, webhooks.sign(SECRET, BODY, now - 600), False),
        ("from the future", BODY, webhooks.sign(SECRET, BODY, now + 600), False),
        ("wrong secret", BODY, webhooks.sign("whsec_other", BODY, now), False),
        ("signature cut short", BODY, good[:-2], False),
        ("no v1", BODY, f"t={now}", False),
        ("garbage", BODY, "hello", False),
        ("empty", BODY, "", False),
    ]


def test_python_snippet_agrees_with_camtrack():
    ns: dict = {}
    exec(_block("python", "def camtrack_signature_ok"), ns)  # noqa: S102 - our own document, under test
    check = ns["camtrack_signature_ok"]
    now = int(time.time())
    for name, body, header, want in _cases(now):
        assert check(SECRET, body, header) is want, name
        assert webhooks.verify_signature(SECRET, body, header, now=now) is want, name  # the reference agrees


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_snippet_agrees_with_camtrack(tmp_path):
    now = int(time.time())
    cases = [{"name": n, "body": b.hex(), "header": h, "want": w} for n, b, h, w in _cases(now)]
    script = _block("js", "function camtrackSignatureOk") + """
const cases = JSON.parse(require("node:fs").readFileSync(process.argv[2], "utf8"));
const bad = cases.filter((c) => camtrackSignatureOk(process.argv[3], Buffer.from(c.body, "hex"), c.header) !== c.want);
console.log(JSON.stringify(bad.map((c) => c.name)));
"""
    (tmp_path / "check.js").write_text(script, encoding="utf-8")
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    out = subprocess.run(["node", str(tmp_path / "check.js"), str(tmp_path / "cases.json"), SECRET],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == []


def test_documented_event_fields_are_the_real_ones(app, client):
    documented = json.loads(_block("json", '"next_since_id"'))["events"][0]
    from backend.app.extensions import db
    from backend.app.models import Camera, Event, Organization, Site

    with app.app_context():
        org = Organization(name="Docs Shop")
        db.session.add(org)
        db.session.flush()
        site = Site(organization_id=org.id, name="Anna Nagar")
        db.session.add(site)
        db.session.flush()
        cam = Camera(organization_id=org.id, site_id=site.id, name="Back door", rtsp_url_encrypted="x",
                     rtsp_url_masked="rtsp://***")
        db.session.add(cam)
        db.session.flush()
        evt = Event(organization_id=org.id, camera_id=cam.id, type="intrusion", severity="high",
                    meta_json={"zone": "Store room", "snapshot_path": "secret/path.jpg"})
        db.session.add(evt)
        db.session.flush()
        real = public_event(evt)
    assert set(real) == set(documented)
    assert set(real["camera"]) == set(documented["camera"]) and set(real["site"]) == set(documented["site"])
    assert real["details"] == {"zone": "Store room"}  # file paths are removed, as the document says
