"""One camera failing while the shop PC is online: the owner is told once, and once when it works again."""

from datetime import datetime, timedelta

import pytest

from backend.app import scheduler
from backend.app.extensions import db
from backend.app.models import AlertDelivery, Camera, EdgeAgent
from backend.app.scheduler import alert_offline_cameras, alert_offline_sites
from tests.test_phase4_rules_engine import _paired, _telegram


@pytest.fixture()
def shop(client, app, monkeypatch):
    _, org_id, agent, cam, key = _paired(client)
    _telegram(app, org_id)
    clock = {"now": datetime(2026, 12, 21, 17, 30)}  # 23:00 in the shop
    ids = {"agent": agent.id, "cam": cam.id}
    second = Camera(organization_id=org_id, site_id=cam.site_id, edge_agent_id=agent.id, name="Back door",
                    rtsp_url_encrypted=cam.rtsp_url_encrypted, rtsp_url_masked="x")
    db.session.add(second)
    db.session.commit()
    ids["second"] = second.id
    from backend.app import camera_status, edge_routes, models

    for module in (scheduler, camera_status, models):
        monkeypatch.setattr(module, "utcnow", lambda: clock["now"])
    monkeypatch.setattr(edge_routes, "_utcnow", lambda: clock["now"])

    class Shop:
        ticks = 0

        def run(self, seconds, cam=None, second=None, pc=True):
            """Pass time in 10 s steps: heartbeats every 10 s, the jobs every 30 s."""
            for _ in range(seconds // 10):
                self.ticks += 1
                clock["now"] += timedelta(seconds=10)
                if pc:
                    cams = [{"camera_id": ids[k], "status": v} for k, v in (("cam", cam), ("second", second)) if v]
                    assert client.post("/api/edge/heartbeat", headers=key, json={"cameras": cams}).status_code == 200
                if self.ticks % 3 == 0:
                    scheduler.mark_stale_cameras_offline(app)
                    alert_offline_sites(app)
                    alert_offline_cameras(app)

        def told(self):
            db.session.expire_all()
            return [r.text for r in AlertDelivery.query.filter_by(organization_id=org_id, kind="notice").order_by(AlertDelivery.id)]

    s = Shop()
    s.ids = ids
    return s


def test_one_dead_camera_is_told_once_with_its_name_and_shop_time_then_recovery(shop):
    shop.run(60, cam="online", second="online")
    shop.run(600, cam="offline", second="online")
    (text,) = shop.told()
    name = db.session.get(Camera, shop.ids["cam"]).name
    assert name in text and "not working since 23:01" in text and "Back door" not in text and "power and cable." in text
    shop.run(120, cam="online", second="online")
    assert len(shop.told()) == 2 and f"{name} working again" in shop.told()[1]
    shop.run(300, cam="offline", second="online")
    assert len(shop.told()) == 3  # a new failure is told again


def test_told_within_two_minutes(shop):
    shop.run(60, cam="online")
    shop.run(120, cam="offline")
    assert len(shop.told()) == 1


def test_a_short_glitch_or_a_moment_back_tells_nobody(shop):
    shop.run(60, cam="online")
    for _ in range(3):  # separate glitches do not add up
        shop.run(60, cam="offline")
        shop.run(120, cam="online")
    assert shop.told() == []
    shop.run(320, cam="offline")
    shop.run(10, cam="online")  # the check runs just now, while it is back for a moment
    shop.run(210, cam="offline")
    assert len(shop.told()) == 1


def test_cameras_that_fail_together_share_one_message(shop):
    shop.run(60, cam="online", second="online")
    shop.run(300, cam="offline", second="offline")
    (text,) = shop.told()
    assert "Back door" in text and db.session.get(Camera, shop.ids["cam"]).name in text and "DVR" in text


def test_a_silent_pc_is_one_message_and_its_cameras_get_time_to_reconnect(shop):
    shop.run(60, cam="online", second="online")
    shop.run(3600, pc=False)
    assert len(shop.told()) == 1 and "offline since" in shop.told()[0]
    shop.run(40, cam="offline", second="offline")  # the PC is back, the cameras are still connecting
    shop.run(300, cam="online", second="online")
    assert len(shop.told()) == 2 and "back online" in shop.told()[1]


def test_a_camera_that_died_with_the_pc_is_told_after_the_pc_returns(shop):
    shop.run(60, cam="online", second="online")
    shop.run(600, pc=False)
    shop.run(300, cam="offline", second="online")
    assert len(shop.told()) == 3 and "not working since" in shop.told()[2] and "Back door" not in shop.told()[2]


def test_a_camera_that_never_worked_is_not_a_failure(shop):
    shop.run(600, cam="offline")
    assert shop.told() == []
    assert db.session.get(EdgeAgent, shop.ids["agent"]).last_heartbeat_at is not None
