"""Phase 3: search events by time, camera and type, and the per-camera timeline.

Event times are stored in UTC. An owner in India (UTC+05:30) asking for "24 December" must get the events
of their 24 December, not the server's.
"""

from datetime import datetime, timedelta

from backend.app.extensions import db
from backend.app.models import Camera, CameraStatusChange, Event
from tests.test_phase2_live_run import _paired_camera, _register


def _evt(cam, at, kind="intrusion", severity="high", feedback=None):
    e = Event(organization_id=cam.organization_id, camera_id=cam.id, type=kind, severity=severity,
              occurred_at=at, meta_json={}, feedback=feedback)
    db.session.add(e)
    return e


def _second_camera(cam, name="Back door"):
    c = Camera(organization_id=cam.organization_id, site_id=cam.site_id, edge_agent_id=cam.edge_agent_id, name=name,
               rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@192.168.1.65:554/")
    db.session.add(c)
    db.session.commit()
    return c


def test_search_uses_the_owners_day_not_the_servers(client, app):
    h, cam, *_ = _paired_camera(client, "tz@example.com")
    # 24 Dec in IST = 23 Dec 18:30 UTC .. 24 Dec 18:30 UTC
    inside = [datetime(2026, 12, 23, 18, 45), datetime(2026, 12, 24, 12, 0), datetime(2026, 12, 24, 18, 29)]
    outside = [datetime(2026, 12, 23, 18, 15), datetime(2026, 12, 24, 18, 31)]
    for at in inside + outside:
        _evt(cam, at)
    db.session.commit()
    res = client.get("/api/events?start=2026-12-24T00:00:00%2B05:30&end=2026-12-25T00:00:00%2B05:30", headers=h)
    assert res.status_code == 200
    got = sorted(e["occurred_at"][:16] for e in res.get_json()["events"])
    assert got == sorted(at.isoformat()[:16] for at in inside)
    assert res.get_json()["total"] == 3
    # older dashboards: a local date plus the browser's UTC offset
    res = client.get("/api/events?start_date=2026-12-24&end_date=2026-12-24&tz_offset_minutes=330", headers=h)
    assert res.get_json()["total"] == 3


def test_filters_by_camera_types_severity_and_rating(client, app):
    h, cam, *_ = _paired_camera(client, "filters@example.com")
    cam2 = _second_camera(cam)
    t = datetime(2026, 12, 20, 10, 0)
    _evt(cam, t, "intrusion", "high", "up")
    _evt(cam, t + timedelta(minutes=1), "line_cross", "low")
    _evt(cam, t + timedelta(minutes=2), "loitering", "medium", "down")
    _evt(cam2, t + timedelta(minutes=3), "intrusion", "high")
    db.session.commit()

    def ids(qs):
        r = client.get(f"/api/events?{qs}", headers=h)
        assert r.status_code == 200, r.get_json()
        return [e["type"] for e in r.get_json()["events"]]
    assert ids(f"camera_id={cam2.id}") == ["intrusion"]
    assert sorted(ids("types=intrusion,loitering")) == ["intrusion", "intrusion", "loitering"]
    assert ids("severity=low") == ["line_cross"]
    assert sorted(ids("feedback=unrated")) == ["intrusion", "line_cross"]
    assert ids(f"camera_id={cam.id}&feedback=down") == ["loitering"]
    body = client.get("/api/events?types=line_cross", headers=h).get_json()
    assert body["events"][0]["label"] == "Crossed a counting line"


def test_pages_cover_every_match_once_even_with_equal_times(client, app):
    h, cam, *_ = _paired_camera(client, "pages@example.com")
    t = datetime(2026, 12, 21, 9, 0)
    for i in range(7):
        _evt(cam, t + timedelta(minutes=i // 2))  # pairs share a time
    db.session.commit()
    seen, cursor, pages = [], None, 0
    while True:
        qs = "limit=3" + (f"&before={cursor}" if cursor else "")
        body = client.get(f"/api/events?{qs}", headers=h).get_json()
        assert body["total"] == 7
        seen += [e["id"] for e in body["events"]]
        pages += 1
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert pages == 3 and len(seen) == 7 and len(set(seen)) == 7
    times = [db.session.get(Event, i).occurred_at for i in seen]
    assert times == sorted(times, reverse=True)


def test_bad_search_input_is_refused_not_ignored(client, app):
    h, *_ = _paired_camera(client, "bad@example.com")
    for qs in ("start=2026-12-24T00:00:00",            # no time zone
               "start=yesterday", "start_date=24/12/2026",
               "start=2026-12-25T00:00:00Z&end=2026-12-24T00:00:00Z",
               "limit=0", "limit=501", "before=nonsense", "severity=urgent", "feedback=maybe",
               "tz_offset_minutes=9999", "camera_id=abc"):
        r = client.get(f"/api/events?{qs}", headers=h)
        assert r.status_code == 400, qs
        assert r.get_json()["error"]


def test_search_never_shows_another_shops_events(client, app):
    h, cam, *_ = _paired_camera(client, "mine@example.com")
    other_h, other_cam, *_ = _paired_camera(client, "theirs@example.com")
    _evt(other_cam, datetime(2026, 12, 22, 8, 0))
    db.session.commit()
    assert client.get("/api/events", headers=h).get_json()["total"] == 0
    assert client.get(f"/api/events?camera_id={other_cam.id}", headers=h).get_json()["events"] == []
    assert client.get("/api/events/types", headers=h).get_json()["types"] == []


def test_event_types_lists_only_what_exists_with_counts(client, app):
    h, cam, *_ = _paired_camera(client, "types@example.com")
    for kind in ("intrusion", "intrusion", "queue_surge", "brand_new_kind"):
        _evt(cam, datetime(2026, 12, 22, 9, 0), kind)
    db.session.commit()
    types = client.get("/api/events/types", headers=h).get_json()["types"]
    assert types[0] == {"type": "intrusion", "label": "Someone in a watched area", "count": 2}
    assert {"type": "brand_new_kind", "label": "Brand new kind", "count": 1} in types


def test_timeline_shows_status_pieces_events_and_recording_state(client, app):
    h, cam, agent, key = _paired_camera(client, "timeline@example.com")
    cam.created_at = datetime(2026, 12, 1)
    day = datetime(2026, 12, 22)
    for at, status, prev in ((day + timedelta(hours=2), "online", None),
                             (day + timedelta(hours=10), "offline", "online"),
                             (day + timedelta(hours=11), "online", "offline")):
        db.session.add(CameraStatusChange(organization_id=cam.organization_id, camera_id=cam.id, status=status,
                                          previous=prev, changed_at=at, source="test"))
    _evt(cam, day + timedelta(hours=9, minutes=30), "intrusion", "high")
    _evt(cam, day + timedelta(days=2), "intrusion", "high")  # outside the window
    db.session.commit()
    res = client.get("/api/events/timeline?start=2026-12-22T00:00:00Z&end=2026-12-23T00:00:00Z", headers=h)
    assert res.status_code == 200
    c = res.get_json()["cameras"][0]
    assert [(s["start"][11:16], s["end"][11:16], s["status"]) for s in c["status_segments"]] == [
        ("00:00", "02:00", "unknown"), ("02:00", "10:00", "online"), ("10:00", "11:00", "offline"),
        ("11:00", "00:00", "online")]
    assert [e["occurred_at"][11:16] for e in c["events"]] == ["09:30"]
    assert c["recording"] == {"status": "not_reported", "ranges": []}
    too_long = client.get("/api/events/timeline?start=2026-12-01T00:00:00Z&end=2026-12-22T00:00:00Z", headers=h)
    assert too_long.status_code == 400


def test_timeline_does_not_claim_status_for_the_future(client, app):
    h, cam, *_ = _paired_camera(client, "future@example.com")
    now = datetime.utcnow()
    start = (now - timedelta(hours=1)).isoformat() + "Z"
    end = (now + timedelta(hours=5)).isoformat() + "Z"
    c = client.get(f"/api/events/timeline?start={start}&end={end}", headers=h).get_json()["cameras"][0]
    last_end = datetime.fromisoformat(c["status_segments"][-1]["end"].rstrip("Z"))
    assert last_end <= datetime.utcnow() + timedelta(seconds=5)


def test_timeline_requires_login_and_zoned_times(client, app):
    assert client.get("/api/events/timeline?start=2026-12-22T00:00:00Z&end=2026-12-23T00:00:00Z").status_code == 401
    h = _register(client, "zoned@example.com")
    assert client.get("/api/events/timeline?start=2026-12-22T00:00:00&end=2026-12-23T00:00:00Z",
                      headers=h).status_code == 400
