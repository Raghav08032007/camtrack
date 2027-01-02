"""Searching in alert photos (backend/app/picture_search.py).

The rules (who may search, switching, deleting, number plates, branches) run with a small stand-in for the picture model: a photo is
"red" or "blue" by its colour. The last tests use the real models and are skipped where they are not downloaded
(python scripts/download_models.py --pictures).
"""

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.app import picture_search as ps
from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, Event, EventPicture, Organization, Site, User
from backend.app.picture_words import to_english
from edge_core import picture_index

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "picture_models"
RED, BLUE, GREY = (0, 0, 255), (255, 0, 0), (128, 128, 128)


class StandIn:
    """Vectors along one axis per colour; the text it "reads" is set by the test, by colour."""

    folder = None

    def __init__(self):
        self.text, self.looked, self.during = {}, 0, None

    def _axis(self, name):
        v = np.zeros(picture_index.DIM, np.float32)
        v[{"red": 0, "blue": 1}.get(name, 2)] = 1.0
        return v

    def _colour(self, img):
        b, _, r = img.reshape(-1, 3).mean(0)
        return "red" if r > b + 50 else "blue" if b > r + 50 else "grey"

    def picture_vectors(self, img):
        self.looked += 1
        if self.during:
            self.during()
        return np.stack([self._axis("other"), self._axis(self._colour(img))])

    def words_vector(self, words):
        return next((self._axis(c) for c in ("red", "blue") if c in words), self._axis("none") * 0)

    def read_text(self, img):
        return [{"text": t, "score": 0.99, "box": []} for t in self.text.get(self._colour(img), [])]


@pytest.fixture()
def model(monkeypatch):
    m = StandIn()
    monkeypatch.setattr(ps, "_get_model", lambda: m)
    monkeypatch.setattr(ps, "installed", lambda: True)
    return m


def _register(client, email):
    body = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                   "password": "password123"}).get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["organization_id"]


def _login(org, role, email, site_ids=None):
    from flask_jwt_extended import create_access_token

    user = User(organization_id=org, email=email, name=role, password_hash="x", role=role, site_ids=site_ids)
    db.session.add(user)
    db.session.commit()
    return {"Authorization": f"Bearer {create_access_token(identity=str(user.id), additional_claims={'org_id': org, 'role': role})}"}


def _camera(app, org, name="Counter", site=None):
    if site is None:
        site = Site(organization_id=org, name=name + " shop")
        db.session.add(site)
        db.session.flush()
    cam = Camera(organization_id=org, site_id=site.id, name=name, rtsp_url_encrypted="x", rtsp_url_masked="x")
    db.session.add(cam)
    db.session.commit()
    return cam


def _photo(app, cam, colour, ago=timedelta(minutes=5), path=None, img=None):
    if path is None:
        if img is None:
            img = np.full((90, 160, 3), colour, np.uint8)
        key = f"org_{cam.organization_id}/snapshots/{uuid.uuid4().hex}.jpg.enc"
        path = app.config["STORAGE"].save_encrypted_bytes(key, cv2.imencode(".jpg", img)[1].tobytes(), app.config["FERNET_KEY"])
    e = Event(organization_id=cam.organization_id, camera_id=cam.id, type="intrusion", severity="high", snapshot_path=path,
              occurred_at=(datetime.now(timezone.utc) - ago).replace(tzinfo=None), meta_json={})
    db.session.add(e)
    db.session.commit()
    return e.id


def _on(client, h):
    r = client.put("/api/search/pictures/settings", headers=h, json={"enabled": True})
    assert r.status_code == 200, r.get_json()


def _ids(client, h, q):
    r = client.get("/api/search/pictures", headers=h, query_string={"q": q})
    assert r.status_code == 200, r.get_json()
    return [e["id"] for e in r.get_json()["events"]]


def test_off_until_the_owner_turns_it_on_and_off_deletes_everything(client, app, model):
    h, org = _register(client, "own@pic.com")
    cam = _camera(app, org)
    red = _photo(app, cam, RED)
    assert ps.run(app) == 0 and model.looked == 0  # nothing is worked out before the owner agrees
    assert client.get("/api/search/pictures/status", headers=h).get_json() == {
        "installed": True, "enabled": False, "photos": 1, "ready": 0, "waiting": 0}
    manager, installer = _login(org, "manager", "m@pic.com"), _login(org, "installer", "i@pic.com")
    for who in (manager, installer):
        assert client.put("/api/search/pictures/settings", headers=who, json={"enabled": True}).status_code == 403
    assert client.get("/api/search/pictures?q=red", headers=installer).status_code == 403
    assert client.get("/api/search/pictures/status", headers=installer).status_code == 403
    assert client.put("/api/search/pictures/settings", headers=h, json={"enabled": "yes"}).status_code == 400
    _on(client, h)
    assert client.get("/api/search/pictures/status", headers=h).get_json()["waiting"] == 1
    assert ps.run(app) == 1
    assert _ids(client, h, "red") == [red] and _ids(client, manager, "red") == [red] and _ids(client, h, "blue") == []
    assert ps.run(app) == 0 and model.looked == 1  # each photo is looked at once
    client.put("/api/search/pictures/settings", headers=h, json={"enabled": False})
    assert EventPicture.query.count() == 0 and _ids(client, h, "red") == []
    assert db.session.get(Event, red).snapshot_path  # the alert and its photo stay
    assert [a.detail for a in AuditLog.query.filter_by(action="PICTURE_SEARCH_SET").order_by(AuditLog.id)] == ["on", "off"]


def test_another_shop_never_appears(client, app, model):
    (h1, o1), (h2, o2) = _register(client, "a@pic.com"), _register(client, "b@pic.com")
    e1, e2 = _photo(app, _camera(app, o1), RED), _photo(app, _camera(app, o2), RED)
    _on(client, h1)
    _on(client, h2)
    assert ps.run(app) == 2
    assert _ids(client, h1, "red") == [e1] and _ids(client, h2, "red") == [e2]
    assert client.get("/api/search/pictures?q=red", headers=h1).get_json()["checked"] == 1  # the other's is not even compared


def test_a_login_for_one_branch_sees_only_its_photos(client, app, model):
    h, org = _register(client, "br@pic.com")
    a, b = _camera(app, org, "North"), _camera(app, org, "South")
    ea, eb = _photo(app, a, RED), _photo(app, b, RED)
    _on(client, h)
    ps.run(app)
    lim = _login(org, "manager", "lim@pic.com", [a.site_id])
    assert sorted(_ids(client, h, "red")) == [ea, eb]
    assert _ids(client, lim, "red") == [ea]
    assert client.get("/api/search/pictures/status", headers=lim).get_json()["photos"] == 1
    # the other branch's camera name is neither used nor confirmed
    r = client.get("/api/search/pictures?q=red south", headers=lim).get_json()
    assert r["chips"] == [] and r["words"] == "red south"


def test_time_and_camera_in_the_question(client, app, model):
    h, org = _register(client, "tc@pic.com")
    gate, park = _camera(app, org, "Main Gate"), _camera(app, org, "Red car park")
    new, old = _photo(app, gate, RED), _photo(app, gate, RED, ago=timedelta(days=3))
    other = _photo(app, park, RED)
    _on(client, h)
    ps.run(app)
    assert sorted(_ids(client, h, "red")) == sorted([new, old, other])
    assert sorted(_ids(client, h, "show me red in the last 2 hours")) == sorted([new, other])
    r = client.get("/api/search/pictures?q=red shirt at the main gate in the last 2 hours", headers=h).get_json()
    assert [e["id"] for e in r["events"]] == [new] and r["words"] == "red shirt"
    assert [c["kind"] for c in r["chips"]] == ["time", "camera"]
    assert client.get("/api/search/pictures?q=red car", headers=h).get_json()["chips"] == []  # not the camera "Red car park"
    r = client.get("/api/search/pictures?q=main gate yesterday", headers=h).get_json()
    assert r["words"] == "" and r["events"] == []
    for bad in ("", "x" * 201):
        assert client.get("/api/search/pictures", headers=h, query_string={"q": bad}).status_code == 400


def test_what_was_worked_out_goes_with_the_photo(client, app, model):
    h, org = _register(client, "del@pic.com")
    cam = _camera(app, org)
    _, e2, e3 = _photo(app, cam, RED), _photo(app, cam, RED, ago=timedelta(days=5)), _photo(app, cam, RED, ago=timedelta(days=9))
    _on(client, h)
    ps.run(app)
    now = datetime.now(timezone.utc)
    r = client.post("/api/privacy/delete-footage", headers=h, json={"start": (now - timedelta(hours=1)).isoformat(), "end": now.isoformat()})
    assert r.get_json()["events_updated"] == 1
    assert {p.event_id for p in EventPicture.query} == {e2, e3}
    app.config["STORAGE"].get_path(db.session.get(Event, e2).snapshot_path).unlink()  # as the retention sweep does
    from backend.app.privacy import _clear_missing_files

    _clear_missing_files(org)
    db.session.commit()
    assert {p.event_id for p in EventPicture.query} == {e3}
    from backend.app.privacy import close_account

    close_account(org)
    assert EventPicture.query.count() == 0


@pytest.mark.parametrize("what", ["photo deleted", "switched off", "event deleted"])
def test_nothing_is_kept_when_the_owner_acts_while_a_photo_is_being_looked_at(client, app, model, what):
    h, org = _register(client, "race@pic.com")
    eid = _photo(app, _camera(app, org), RED)
    _on(client, h)

    def act():
        if what == "photo deleted":
            db.session.get(Event, eid).snapshot_path = None
        elif what == "switched off":
            ps.switch(org, False)
        else:
            db.session.delete(db.session.get(Event, eid))
        db.session.commit()

    model.during = act
    ps.run(app)
    assert model.looked == 1 and EventPicture.query.count() == 0


def test_text_in_the_photo(client, app, model):
    h, org = _register(client, "txt@pic.com")
    cam = _camera(app, org)
    red, blue = _photo(app, cam, RED), _photo(app, cam, BLUE)
    model.text = {"red": ["SPEED COURIER", "person 0.87", "2026-12-31 22:10:04", "FRAGILE", "4521"], "blue": ["SPEED LIMIT"]}
    _on(client, h)
    ps.run(app)
    assert EventPicture.query.filter_by(event_id=red).one().text_read == "SPEED COURIER\nFRAGILE\n4521"  # not our own label, nor the clock
    r = client.get("/api/search/pictures?q=speed courier", headers=h).get_json()["events"]
    assert [(e["id"], e["text_found"]) for e in r] == [(red, "SPEED COURIER")]
    assert _ids(client, h, "speed couriar") == [red]  # one letter wrong
    assert sorted(_ids(client, h, "speed")) == [red, blue]
    assert _ids(client, h, "spend") == []


PLATES = [["TN 09 AB 1234"], ["TN09AB1234"], ["TN O9 AB 1Z34"], ["TN 09 AB", "1234"], ["TN09", "AB1234"], ["22 BH 1234 AA"], ["DL 3C AB 1234"],
          ["KA05 MZ 77"], ["PARKED KA 05 MJ 9921 HERE"], ["IND TN 38 CX 4410"], ["TN-37", "BZ-9087"], ["DL 3C", "AB 1234"]]


@pytest.mark.parametrize("lines", PLATES, ids=lambda x: "|".join(x))
def test_number_plates_are_not_kept_unless_plate_reading_is_on(client, app, model, lines):
    h, org = _register(client, "pl@pic.com")
    eid = _photo(app, _camera(app, org), RED)
    model.text = {"red": ["MILK VAN", *lines]}
    _on(client, h)
    ps.run(app)
    assert db.session.get(EventPicture, 1).text_read == "MILK VAN"
    assert ps.without_plates(["OPEN 24 HOURS", "SPEED COURIER 4521", "AMUL MILK 500ML", "ROOM 12", "ORDER 88"]) == [
        "OPEN 24 HOURS", "SPEED COURIER 4521", "AMUL MILK 500ML", "ROOM 12", "ORDER 88"]
    # with plate reading on they are kept, and turning it off removes them again
    client.put("/api/vehicles/settings", headers=h, json={"plate_reading_enabled": True})
    EventPicture.query.delete()
    db.session.commit()
    ps.run(app)
    assert db.session.query(EventPicture).filter_by(event_id=eid).one().text_read.split("\n") == ["MILK VAN", *lines]
    client.put("/api/vehicles/settings", headers=h, json={"plate_reading_enabled": False})
    db.session.expire_all()
    assert db.session.query(EventPicture).filter_by(event_id=eid).one().text_read == "MILK VAN"


def test_the_alert_and_its_event_share_a_photo_and_a_result(client, app, model):
    h, org = _register(client, "twin@pic.com")
    cam = _camera(app, org)
    first = _photo(app, cam, RED)
    _photo(app, cam, RED, path=db.session.get(Event, first).snapshot_path)
    _on(client, h)
    assert ps.run(app) == 2 and model.looked == 1
    assert len(_ids(client, h, "red")) == 1


def test_a_damaged_photo_is_passed_over_once(client, app, model, caplog):
    h, org = _register(client, "bad@pic.com")
    cam = _camera(app, org)
    good = _photo(app, cam, RED)
    key = app.config["STORAGE"].save_bytes(f"org_{org}/snapshots/bad.jpg.enc", b"not a photo")
    _photo(app, cam, RED, path=key)
    _photo(app, cam, RED, path=f"org_{org}/snapshots/none.jpg.enc")
    _on(client, h)
    assert ps.run(app) == 3 and ps.run(app) == 0
    assert _ids(client, h, "red") == [good]


def test_a_new_model_looks_again(client, app, model, monkeypatch):
    h, org = _register(client, "new@pic.com")
    red = _photo(app, _camera(app, org), RED)
    _on(client, h)
    ps.run(app)
    monkeypatch.setattr(picture_index, "MODEL_NAME", "another/1")
    assert _ids(client, h, "red") == []  # vectors of two models are never compared
    assert ps.run(app) == 1 and _ids(client, h, "red") == [red] and EventPicture.query.count() == 1


def test_without_the_models_everything_else_works(client, app, tmp_path):
    app.config["PICTURE_MODELS_DIR"] = str(tmp_path)
    h, org = _register(client, "none@pic.com")
    _photo(app, _camera(app, org), RED)
    r = client.put("/api/search/pictures/settings", headers=h, json={"enabled": True})
    assert r.status_code == 409 and r.get_json()["reason_code"] == "PICTURES_NOT_INSTALLED"
    assert client.get("/api/search/pictures/status", headers=h).get_json()["installed"] is False
    db.session.get(Organization, org).picture_search_enabled = True  # turned on once, then the models were removed
    db.session.commit()
    assert ps.run(app) == 0 and _ids(client, h, "red") == []
    assert client.get("/api/search?q=alerts today", headers=h).status_code == 200


def test_a_failing_model_does_not_break_the_job(client, app, model, caplog):
    h, org = _register(client, "fail@pic.com")
    red = _photo(app, _camera(app, org), RED)
    _on(client, h)

    def boom():
        raise RuntimeError("model trouble")

    model.during = boom
    with caplog.at_level(logging.ERROR):
        assert ps.run(app) == 0
    model.during = None
    assert ps.run(app) == 1 and _ids(client, h, "red") == [red]


def test_the_export_has_the_text_and_backups_leave_the_table_out(client, app, model):
    from backend.app import backup

    h, org = _register(client, "exp@pic.com")
    _photo(app, _camera(app, org), RED)
    model.text = {"red": ["FRAGILE"]}
    _on(client, h)
    ps.run(app)
    rows = json.loads(client.get("/api/privacy/export", headers=h).data)["tables"]["event_pictures"]
    assert rows[0]["text_read"] == "FRAGILE" and rows[0]["vectors"] is None
    assert "event_pictures" in backup.NOT_KEPT


@pytest.mark.parametrize("words,english", [
    ("சிவப்பு பை", "red bag"), ("நாயுடன் ஒருவர்", "dog person"), ("நீல நிற காரில்", "blue car"), ("பேருந்தில் மக்கள்", "bus people"),
    ("மோட்டார் சைக்கிள்", "motorcycle"), ("लाल शर्ट वाला आदमी", "red shirt man"), ("बस", "bus"), ("दुकान में आदमी", "shop man"), ("கடையில் பெண்", "shop woman"), ("कारखाना", "कारखाना"), ("red car", "red car")])
def test_tamil_and_hindi_words(words, english):
    assert to_english(words) == english


def test_the_download_keeps_only_the_right_file(tmp_path, monkeypatch, capsys):
    import hashlib
    import io

    from scripts import download_models as dl

    good = b"the real model"
    monkeypatch.setattr(picture_index, "FILES", {"m.onnx": ("https://example.invalid/m", hashlib.sha256(good).hexdigest())})
    monkeypatch.setattr(dl.urlrequest, "urlopen", lambda *a, **k: io.BytesIO(b"something else"))
    with pytest.raises(SystemExit):
        dl.pictures(tmp_path)
    assert list(tmp_path.iterdir()) == []
    monkeypatch.setattr(dl.urlrequest, "urlopen", lambda *a, **k: io.BytesIO(good))
    dl.pictures(tmp_path)
    assert (tmp_path / "m.onnx").read_bytes() == good and len(list(tmp_path.iterdir())) == 1


# -- with the real models ----------------------------------------------------------------------------------------
real = pytest.mark.skipif(not picture_index.installed(MODELS), reason="picture models not downloaded")


@pytest.fixture(scope="module")
def engine():
    return picture_index.PictureModel(MODELS, threads=4)


def test_a_photo_is_looked_at_whole_and_in_parts():
    def shapes(h, w):
        return [p.shape[:2] for p in picture_index.parts(np.zeros((h, w, 3), np.uint8))]

    assert shapes(1080, 1920) == [(1080, 1920)] + [(1080, 1080)] * 3 + [(540, 540)] * 8
    assert shapes(1920, 1080) == [(1920, 1080)] + [(1080, 1080)] * 3 + [(540, 540)] * 8
    assert shapes(500, 500) == [(500, 500)] + [(250, 250)] * 4
    assert shapes(90, 160) == [(90, 160)] + [(90, 90)] * 3
    assert len(shapes(400, 6000)) == picture_index.MAX_PARTS  # and its vectors fit in the table
    assert picture_index.MAX_PARTS * picture_index.DIM * 2 <= 65535


@real
def test_real_text_reading(engine):
    img = np.full((360, 640, 3), 235, np.uint8)
    cv2.putText(img, "SPEED COURIER 4521", (60, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)
    cv2.putText(img, "FRAGILE", (200, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 160), 2)
    assert [r["text"].replace(" ", "") for r in engine.read_text(img)] == ["SPEEDCOURIER4521", "FRAGILE"]
    assert engine.read_text(np.full((360, 640, 3), 127, np.uint8)) == []


@real
def test_real_search_from_photo_to_result(client, app, engine, monkeypatch):
    app.config["PICTURE_MODELS_DIR"] = str(MODELS)
    monkeypatch.setattr(ps, "_get_model", lambda: engine)
    h, org = _register(client, "real@pic.com")
    cam = _camera(app, org)
    red = np.full((360, 640, 3), 240, np.uint8)
    cv2.circle(red, (320, 180), 120, (0, 0, 220), -1)
    writing = np.full((360, 640, 3), 235, np.uint8)
    cv2.putText(writing, "SPEED COURIER", (60, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (20, 20, 20), 4)
    e_red, e_text = _photo(app, cam, None, img=red), _photo(app, cam, None, img=writing)
    _on(client, h)
    assert ps.run(app) == 2
    assert _ids(client, h, "a red circle")[0] == e_red
    assert _ids(client, h, "speed courier")[0] == e_text
    assert _ids(client, h, "an elephant in the forest") == []
