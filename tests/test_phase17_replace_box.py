"""A new shop PC takes over from the old one: its cameras move, and only a real replacement is accepted."""

from datetime import timedelta

import pytest

from backend.app.extensions import db
from backend.app.models import Camera, EdgeAgent, User
from backend.app.scheduler import alert_offline_sites, utcnow
from tests.test_phase16_agent_package import _cameras, _pair, _shop


@pytest.fixture()
def swap(client):
    head, site = _shop(client, "swap@example.com")
    old = _pair(client, head, site)
    cams = []
    for name in ("Till", "Door"):
        cam = client.post("/api/cameras", headers=head, json={"name": name, "site_id": site, "rtsp_url": "rtsp://192.168.1.20:554/s1"}).get_json()
        db.session.get(Camera, cam["id"]).edge_agent_id = old["agent_id"]
        cams.append(cam["id"])
    db.session.commit()
    _beat(old, 600)
    new = _pair(client, head, site)  # no old key: another PC, or a fresh install
    _beat(new, 0)
    return head, site, old, new, cams


def _beat(box, seconds_ago):
    db.session.get(EdgeAgent, box["agent_id"]).last_heartbeat_at = utcnow() - timedelta(seconds=seconds_ago)
    db.session.commit()


def _replace(client, head, new, old):
    return client.post(f"/api/edge-agents/{new['agent_id']}/replace", headers=head, json={"old_agent_id": old["agent_id"]})


def test_cameras_move_and_the_old_box_is_gone(client, app, swap):
    head, _, old, new, cams = swap
    assert _cameras(client, new["api_key"]) == []  # the problem: connected, but watching nothing
    counts = {a["id"]: a["camera_count"] for a in client.get("/api/edge-agents", headers=head).get_json()["edge_agents"]}
    assert counts == {old["agent_id"]: 2, new["agent_id"]: 0}
    res = _replace(client, head, new, old)
    assert res.status_code == 200 and res.get_json()["moved"] == 2
    assert _cameras(client, new["api_key"]) == cams
    assert client.get("/api/edge/config", headers={"X-API-Key": old["api_key"]}).status_code == 401
    assert alert_offline_sites(app) == 0  # nobody is told that a removed box is offline


def test_refused_while_the_old_box_works_or_the_new_one_does_not(client, swap):
    head, _, old, new, cams = swap
    _beat(old, 5)
    assert _replace(client, head, new, old).get_json()["reason_code"] == "OLD_BOX_ONLINE"
    assert _cameras(client, old["api_key"]) == cams
    _beat(old, 600)
    _beat(new, 600)
    assert _replace(client, head, new, old).get_json()["reason_code"] == "AGENT_OFFLINE"
    assert _replace(client, head, old, old).status_code == 409
    for bad in (None, "1", True):
        assert client.post(f"/api/edge-agents/{new['agent_id']}/replace", headers=head, json={"old_agent_id": bad}).status_code == 400
    assert Camera.query.filter_by(edge_agent_id=old["agent_id"]).count() == 2


def test_never_across_shops_or_branches_and_only_the_owner(client, swap):
    head, _, old, new, cams = swap
    thief, thief_site = _shop(client, "thief@example.com")
    theirs = _pair(client, thief, thief_site)
    _beat(theirs, 0)
    assert _replace(client, thief, theirs, old).status_code == 404
    assert _replace(client, thief, new, old).status_code == 404
    branch = client.post("/api/sites", headers=head, json={"name": "Second"}).get_json()["id"]
    other = _pair(client, head, branch)
    _beat(other, 0)
    assert _replace(client, head, other, old).get_json()["reason_code"] == "DIFFERENT_SITE"
    user = User.query.filter_by(email="swap@example.com").one()
    for role in ("manager", "installer"):
        user.role = role
        db.session.commit()
        assert _replace(client, head, new, old).status_code == 403
    assert Camera.query.filter_by(edge_agent_id=old["agent_id"]).count() == len(cams)
