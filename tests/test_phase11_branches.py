"""Phase 11: several branches in one account. Branch-limited logins, fail-closed endpoints, and roll-ups that add up."""

import random
from datetime import datetime, timedelta

from backend.app import edge_routes
from backend.app.branches import BRANCH_SCOPED, summary
from backend.app.extensions import db
from backend.app.models import AlertDelivery, AuditLog, Camera, EdgeAgent, Event, utcnow
from tests.test_phase2_live_run import _iso, _register


def _login(client, email):
    tok = client.post("/api/auth/login", json={"email": email, "password": "password123"}).get_json()
    return {"Authorization": f"Bearer {tok['access_token']}"}


def _two_branches(client, email):
    """An owner with two branches, a paired agent and one camera in each, and a manager."""
    edge_routes._PAIR_ATTEMPTS.clear()
    h = _register(client, email)
    out = {"h": h, "sites": [], "cams": [], "agents": []}
    for name in ("Anna Nagar", "T Nagar"):
        site = client.post("/api/sites", headers=h, json={"name": name}).get_json()
        code = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]
        paired = client.post("/api/edge/pair", json={"code": code, "agent_name": name}).get_json()
        agent = db.session.get(EdgeAgent, paired["agent_id"])
        cam = Camera(organization_id=agent.organization_id, site_id=site["id"], edge_agent_id=agent.id,
                     name=f"{name} door", rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@192.168.1.64:554/")
        db.session.add(cam)
        db.session.commit()
        out["sites"].append(site)
        out["cams"].append(cam)
        out["agents"].append({"X-API-Key": paired["api_key"]})
    mgr = f"mgr-{email}"
    res = client.post("/api/users/invite", headers=h, json={"name": "Priya", "email": mgr, "password": "password123",
                                                         "role": "manager", "site_ids": [out["sites"][0]["id"]]})
    assert res.status_code == 201, res.get_json()
    out["user_id"] = res.get_json()["user"]["id"]
    out["mh"] = _login(client, mgr)
    return out


def _event(client, ak, cam, kind="intrusion", sev="high", when=None, snapshot=None):
    body = {"camera_id": cam.id, "type": kind, "severity": sev, "occurred_at": _iso(when or utcnow())}
    res = client.post("/api/edge/events", headers=ak, json=body)
    assert res.status_code == 201, res.get_json()
    evt = db.session.get(Event, res.get_json()["event"]["id"])
    if snapshot:
        evt.snapshot_path = snapshot
        db.session.commit()
    return evt.id


def test_a_branch_limited_manager_sees_only_their_branch(client, app):
    b = _two_branches(client, "br1@example.com")
    mh, (a_cam, t_cam), (a_ak, t_ak) = b["mh"], b["cams"], b["agents"]
    org = a_cam.organization_id
    ea = _event(client, a_ak, a_cam, snapshot=f"org_{org}/a.jpg")
    et = _event(client, t_ak, t_cam, snapshot=f"org_{org}/t.jpg")
    for key in (f"org_{org}/a.jpg", f"org_{org}/t.jpg", f"org_{org}/loose.jpg"):  # real files, so a 404 means refused
        app.config["STORAGE"].save_bytes(key, b"\xff\xd8 test jpeg " + key.encode())
    assert client.get(f"/api/storage/org_{org}/a.jpg", headers=mh).status_code == 200
    assert client.get(f"/api/storage/org_{org}/t.jpg", headers=b["h"]).status_code == 200
    assert client.get(f"/api/storage/org_{org}/loose.jpg", headers=b["h"]).status_code == 200
    assert client.get(f"/api/storage/org_{org}/loose.jpg", headers=mh).status_code == 404  # not tied to their branch

    me = client.get("/api/auth/me", headers=mh).get_json()["user"]
    assert me["site_ids"] == [b["sites"][0]["id"]]
    assert [s["name"] for s in client.get("/api/sites", headers=mh).get_json()["sites"]] == ["Anna Nagar"]
    assert [c["id"] for c in client.get("/api/cameras", headers=mh).get_json()["cameras"]] == [a_cam.id]
    assert [e["id"] for e in client.get("/api/events", headers=mh).get_json()["events"]] == [ea]
    assert client.get(f"/api/events/{ea}", headers=mh).status_code == 200
    for url in (f"/api/events/{et}", f"/api/cameras/{t_cam.id}", f"/api/cameras/{t_cam.id}/stream-url",
                f"/api/cameras/{t_cam.id}/live/frame", f"/api/storage/org_{org}/t.jpg"):
        assert client.get(url, headers=mh).status_code == 404, url
    assert client.post(f"/api/cameras/{t_cam.id}/live/start", headers=mh).status_code == 404
    assert client.patch(f"/api/events/{et}/feedback", headers=mh, json={"feedback": "up"}).status_code == 404
    assert client.post("/api/search/feedback", headers=mh, json={"query": "x", "event_id": et,
                                                                 "relevant": True}).status_code == 404
    # search: another branch's camera name is neither matched nor shown
    s = client.get("/api/search?q=intrusion at t nagar door", headers=mh).get_json()
    assert [e["id"] for e in s["events"]] == [ea] and "T Nagar door" not in str(s["understood"])
    assert [e["id"] for e in client.get("/api/events/search", headers=mh).get_json()["events"]] == [ea]
    # the owner still sees both
    assert len(client.get("/api/events", headers=b["h"]).get_json()["events"]) == 2
    summ = client.get("/api/branches/summary", headers=mh).get_json()
    assert [r["name"] for r in summ["branches"]] == ["Anna Nagar"] and summ["limited_to_branches"] == [b["sites"][0]["id"]]


def test_every_other_endpoint_is_closed_to_branch_limited_logins(client, app):
    b = _two_branches(client, "br2@example.com")
    mh = b["mh"]
    assert BRANCH_SCOPED <= {r.endpoint for r in app.url_map.iter_rules()}  # no misspelt (silently closed) names
    checked, leaks = 0, []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/") or rule.endpoint in BRANCH_SCOPED:
            continue
        method = next((m for m in ("GET", "POST", "PUT", "PATCH", "DELETE") if m in rule.methods), None)
        if method is None:
            continue
        url = rule.rule
        for arg in rule.arguments:
            url = url.replace(f"<int:{arg}>", "1").replace(f"<path:{arg}>", "x/y").replace(f"<{arg}>", "x")
        res = client.open(url, method=method, headers=mh, json={})
        checked += 1
        # refused either way: by the branch guard, or first by the role guard (Phase 12) for owner-only pages
        if res.status_code != 403 or (res.get_json() or {}).get("reason_code") not in ("BRANCH_LIMITED", "ROLE_REQUIRED"):
            leaks.append((rule.endpoint, url, res.status_code))
    assert checked > 150 and leaks == []
    # the same endpoints still work for the owner (spot check)
    assert client.get("/api/alert-rules", headers=b["h"]).status_code == 200


def test_branch_access_changes_apply_at_once_and_only_the_owner_sets_them(client, app):
    b = _two_branches(client, "br3@example.com")
    uid, (sa, st) = b["user_id"], b["sites"]
    assert client.get("/api/alert-rules", headers=b["mh"]).status_code == 403
    # owner widens to every branch: the same token works at once
    assert client.put(f"/api/users/{uid}/branches", headers=b["h"], json={"site_ids": None}).status_code == 200
    assert client.get("/api/alert-rules", headers=b["mh"]).status_code == 200
    assert len(client.get("/api/cameras", headers=b["mh"]).get_json()["cameras"]) == 2
    # and narrows to the other branch
    assert client.put(f"/api/users/{uid}/branches", headers=b["h"], json={"site_ids": [st["id"]]}).status_code == 200
    assert [c["site_id"] for c in client.get("/api/cameras", headers=b["mh"]).get_json()["cameras"]] == [st["id"]]
    assert client.put(f"/api/users/{uid}/branches", headers=b["mh"], json={"site_ids": None}).status_code == 403
    other = _register(client, "br3-other@example.com")
    other_site = client.get("/api/sites", headers=other).get_json()["sites"][0]["id"]
    assert client.put(f"/api/users/{uid}/branches", headers=b["h"], json={"site_ids": [other_site]}).status_code == 400
    assert client.put(f"/api/users/{uid}/branches", headers=b["h"], json={"site_ids": []}).status_code == 400
    owner_id = client.get("/api/auth/me", headers=b["h"]).get_json()["user"]["id"]
    assert client.put(f"/api/users/{owner_id}/branches", headers=b["h"], json={"site_ids": [sa["id"]]}).status_code == 400
    assert AuditLog.query.filter_by(action="USER_BRANCHES_SET").count() == 3  # invite + 2 changes


def test_branch_roll_up_matches_the_event_log(client, app):
    b = _two_branches(client, "br4@example.com")
    (a_cam, t_cam), (a_ak, t_ak) = b["cams"], b["agents"]
    org = a_cam.organization_id
    start, end = datetime(2026, 12, 20, 0, 0), datetime(2026, 12, 21, 0, 0)
    rnd = random.Random(11)
    made = []
    for i in range(60):
        cam, ak = (a_cam, a_ak) if rnd.random() < 0.6 else (t_cam, t_ak)
        when = start + timedelta(minutes=rnd.randint(-120, 26 * 60))  # some fall outside the window
        sev = rnd.choice(["low", "medium", "high", "critical"])
        made.append((_event(client, ak, cam, rnd.choice(["intrusion", "loitering"]), sev, when), cam, when, sev))
    for eid, *_ in made[:10]:  # the owner rates some
        db.session.get(Event, eid).feedback = "up"
    for eid, *_ in made[10:14]:  # some alerts went out
        db.session.add(AlertDelivery(organization_id=org, kind="alert", event_id=eid, status="sent"))
    # the same event sent on a second channel, and a failed send: still one alert, and failures do not count
    db.session.add(AlertDelivery(organization_id=org, kind="alert", event_id=made[10][0], status="sent"))
    db.session.add(AlertDelivery(organization_id=org, kind="alert", event_id=made[20][0], status="failed"))
    a_cam.status = "online"
    db.session.commit()

    out = summary(org, start, end)
    assert out["adds_up"] is True
    rows = {r["site_id"]: r for r in out["branches"]}
    for cam in (a_cam, t_cam):
        inside = [(e, s) for e, c, w, s in made if c.id == cam.id and start <= w < end]
        r = rows[cam.site_id]
        assert r["events"] == len(inside)
        assert r["needs_a_look"] == sum(1 for e, s in inside if s in ("high", "critical")
                                        and db.session.get(Event, e).feedback is None)
        assert sum(r["by_severity"].values()) == r["events"]
        assert r["alerts_sent"] == sum(1 for e, *_ in made[10:14] if db.session.get(Event, e).camera_id == cam.id
                                       and start <= db.session.get(Event, e).occurred_at < end)
    assert out["totals"]["events"] == sum(1 for _, _, w, _ in made if start <= w < end)
    assert out["totals"]["alerts_sent"] == sum(1 for e, c, w, _ in made[10:14] if start <= w < end)
    assert out["totals"]["events_per_camera"] == round(out["totals"]["events"] / out["totals"]["cameras"], 1)
    assert (rows[a_cam.site_id]["online"], rows[t_cam.site_id]["online"]) == (1, 0)
    # "Main Site" (created at sign-up, no cameras) is listed with zeros, not hidden
    assert any(r["cameras"] == 0 and r["events"] == 0 for r in out["branches"])

    api = client.get(f"/api/branches/summary?start={_iso(start)}&end={_iso(end)}", headers=b["h"]).get_json()
    assert api["branches"] == out["branches"] and api["totals"] == out["totals"]
    assert client.get("/api/branches/summary?days=5", headers=b["h"]).status_code == 400
