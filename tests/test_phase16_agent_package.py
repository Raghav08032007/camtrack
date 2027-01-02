"""The packaged agent must carry the data files its code opens; tests from source cannot notice a missing one."""

import importlib.util
import os
import sys
import threading
from pathlib import Path

import cv2
import pytest

from edge_core import privacy

ROOT = Path(__file__).resolve().parents[1]


def _packed_files(monkeypatch, *args):
    spec = importlib.util.spec_from_file_location("build_agent_exe", ROOT / "scripts" / "build_agent_exe.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    seen = []
    monkeypatch.setattr(build.subprocess, "run", lambda cmd, **kw: seen.append(cmd))
    monkeypatch.setattr(sys, "argv", ["build_agent_exe.py", *args])
    build.main()
    (cmd,) = [c for c in seen if c[-1].endswith("agent_main.py")]  # the program that runs on the shop PC
    pairs = [cmd[i + 1].rsplit(build.SEP, 1) for i, a in enumerate(cmd) if a == "--add-data"]
    return {f"{dest}/{Path(src).name}": Path(src) for src, dest in pairs}


@pytest.mark.parametrize("args", [(), pytest.param(("--setup",), marks=pytest.mark.skipif(os.name != "nt", reason="Windows build"))])
def test_face_detector_and_model_are_packed(monkeypatch, args):
    opened = []
    real = cv2.CascadeClassifier
    monkeypatch.setattr(privacy, "_LOCAL", threading.local())
    monkeypatch.setattr(privacy.cv2, "CascadeClassifier", lambda path: opened.append(path) or real(path))
    assert not privacy._get_face_cascade().empty()
    packed = _packed_files(monkeypatch, *args)
    # the program looks in <unpacked>/cv2/data for exactly the file the code opens
    face = packed[f"cv2/data/{Path(opened[0]).name}"]
    assert face.is_file() and not real(str(face)).empty()
    assert packed["models/yolox_nano.onnx"].is_file()


# --- running the setup again on a PC that is already connected ---

@pytest.mark.skipif(os.name != "nt", reason="Windows build")
def test_the_setup_window_loads_nothing_heavy():
    """Hundreds of camera and AI files in the setup itself kept its window away for minutes on a first start."""
    import subprocess

    code = ("import sys; sys.path.insert(0, 'edge-agent'); import win_setup, pairing; "
            "print([m for m in ('cv2', 'numpy', 'onnxruntime', 'edge_core', 'agent') if m in sys.modules])")
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True).stdout.strip() == "[]"


def _shop(client, email, name="Main Shop"):
    body = {"email": email, "password": "Sup3r-secret-pass!", "name": "Owner", "organization_name": f"Org {email}"}
    reg = client.post("/api/auth/register", json=body).get_json()
    head = {"Authorization": f"Bearer {reg['access_token']}"}
    return head, client.post("/api/sites", headers=head, json={"name": name}).get_json()["id"]


def _pair(client, head, site_id, key=None):
    from backend.app import edge_routes

    edge_routes._PAIR_ATTEMPTS.clear()
    code = client.post(f"/api/sites/{site_id}/pairing-code", headers=head, json={}).get_json()["code"]
    res = client.post("/api/edge/pair", json={"code": code}, headers={"X-API-Key": key} if key else {})
    assert res.status_code == 201
    return res.get_json()


def _cameras(client, key):
    res = client.get("/api/edge/config", headers={"X-API-Key": key})
    assert res.status_code == 200
    return [c["id"] for c in res.get_json()["cameras"]]


def test_pairing_again_keeps_the_box_and_its_cameras(client):
    from backend.app.extensions import db
    from backend.app.models import Camera, EdgeAgent

    head, site = _shop(client, "again@example.com")
    first = _pair(client, head, site)
    cam = client.post("/api/cameras", headers=head,
                      json={"name": "Till", "site_id": site, "rtsp_url": "rtsp://192.168.1.20:554/s1"}).get_json()
    row = db.session.get(Camera, cam["id"])
    row.edge_agent_id = first["agent_id"]
    db.session.commit()
    assert _cameras(client, first["api_key"]) == [cam["id"]]
    again = _pair(client, head, site, first["api_key"])
    assert again["agent_id"] == first["agent_id"]
    assert EdgeAgent.query.filter_by(site_id=site).count() == 1
    assert _cameras(client, again["api_key"]) == [cam["id"]]


def test_a_key_from_elsewhere_never_takes_over_a_box(client):
    head, site = _shop(client, "one@example.com")
    other_head, other_site = _shop(client, "two@example.com")
    mine = _pair(client, head, site)
    theirs = _pair(client, other_head, other_site)
    second_site = client.post("/api/sites", headers=head, json={"name": "Second Shop"}).get_json()["id"]
    for target, key in ((site, theirs["api_key"]), (second_site, mine["api_key"]), (site, "ct_made-up")):
        new = _pair(client, head, target, key)
        assert new["agent_id"] not in (mine["agent_id"], theirs["agent_id"])
        assert new["api_key"] != key and new["site_id"] == target


@pytest.mark.parametrize("server, sent", [("https://a.example", "ct_old"), ("https://a.example/", "ct_old"), ("https://b.example", None)])
def test_the_key_goes_only_to_the_server_that_issued_it(monkeypatch, tmp_path, server, sent):
    sys.path.insert(0, str(ROOT / "edge-agent"))
    import pairing
    import yaml

    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({"backend_url": "https://a.example", "api_key": "ct_old"}), encoding="utf-8")
    calls = []

    class Reply:
        ok = True

        @staticmethod
        def json():
            return {"agent_id": 1, "api_key": "ct_new"}

    monkeypatch.setattr(pairing.requests, "post", lambda url, **kw: calls.append((url, kw)) or Reply)
    pairing.pair_with_code("ABC123", str(cfg), server=server)
    assert calls[0][1]["headers"].get("X-API-Key") == sent
    assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["api_key"] == "ct_new"
