"""Search in alert photos: by what they show ("a man with a red bag") and by the text that can be read in them.

A background job looks at each alert photo once and keeps two things (event_pictures): vectors that describe the photo
(edge_core/picture_index.py) and the text it could read. A question becomes a vector too and is compared with them. All of it
runs on this server; no photo or question goes to another company.

- Off until the owner turns it on, per shop: it describes the people in the photos. Turning it off deletes the vectors and text.
- Needs the models (scripts/download_models.py --pictures). Without them CamTrack works as before and says so.
- What was worked out from a photo is deleted with the photo (forget_deleted, called by privacy.py).
- Number plates: text that looks like a plate is left out unless plate reading is on for the shop.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from flask import Flask, current_app
from sqlalchemy.exc import IntegrityError

from backend.app.extensions import db
from backend.app.models import Camera, Event, EventPicture, Organization
from backend.app.picture_words import to_english
from edge_core import picture_index
from edge_core.plates import STATE_CODES, TO_LETTER, normalise, repair

logger = logging.getLogger("camtrack.pictures")

RUN_SECONDS = 50.0  # one run of the job; the next one follows a few seconds later
IDLE_SECONDS = 600.0  # the models leave memory after this long without use
MAX_PHOTOS = 10000  # newest photos compared with a question
MAX_RESULTS = 48
# How well a photo must fit: at least this, and at least this share of the best one. Chosen on labelled photos and shop
# videos (docs/DECISIONS.md): lower finds more, but shows more wrong photos and more for things that are nowhere.
MIN_FIT, MIN_SHARE = 0.085, 0.6

_model: Optional[picture_index.PictureModel] = None
_model_lock = threading.Lock()
_last_used = 0.0


# -- the models --------------------------------------------------------------------------------------------------
def _folder() -> Path:
    return Path(current_app.config["PICTURE_MODELS_DIR"])


def installed() -> bool:
    return picture_index.installed(_folder())


def _get_model() -> picture_index.PictureModel:
    global _model, _last_used
    with _model_lock:
        _last_used = time.monotonic()
        if _model is None or _model.folder != _folder():
            threads = int(current_app.config.get("PICTURE_THREADS") or 0) or min(4, max(1, (os.cpu_count() or 2) // 2))
            _model = picture_index.PictureModel(_folder(), threads)
        return _model


def _rest() -> None:
    """Give the memory back when nobody has searched and no photo has come for a while."""
    global _model
    with _model_lock:
        if _model is not None and time.monotonic() - _last_used > IDLE_SECONDS:
            _model = None


# -- number plates in text ---------------------------------------------------------------------------------------
def _plate_like(text: str) -> bool:
    """A whole plate, or the first part of one (plates on two lines), with look-alike characters allowed."""
    words = re.findall(r"[A-Za-z0-9]+", text)
    for i in range(len(words)):
        for j in range(i + 1, min(len(words), i + 5) + 1):
            t = normalise("".join(words[i:j]))
            digits = sum(c.isdigit() for c in t)
            if not 4 <= len(t) <= 11 or digits == 0 or digits == len(t):
                continue
            if len(t) >= 6 and digits >= 3 and repair(t)["valid"]:
                return True
            state = "".join(TO_LETTER.get(c, c) for c in t[:2])
            if state in STATE_CODES and (digits >= 3 or (len(t) <= 6 and t[2:4].isdigit())):
                return True
    return False


def without_plates(lines: list[str]) -> list[str]:
    drop = {i for i, line in enumerate(lines) if _plate_like(line)}
    for i in range(len(lines) - 1):  # a plate on two lines: "TN 09 AB" over "1234"
        a, b = normalise(lines[i]), normalise(lines[i + 1])
        if i in drop and len(b) <= 6 and any(c.isdigit() for c in b):
            drop.add(i + 1)
        elif 3 <= len(a) + len(b) <= 11 and len(b) <= 6 and _plate_like(a + b):
            drop |= {i, i + 1}
    return [line for i, line in enumerate(lines) if i not in drop]


# CamTrack draws a box and "person 0.87" on alert photos, and cameras print the date and time: neither is in the scene
_OVERLAY = re.compile(r"^[a-z ]+\s?[01][.,]\d{1,2}$|^(?=.*[:/])[\d\s:/.,\-]*$|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2}:\d{2}:\d{2}", re.I)


def _useful(lines: list[str]) -> list[str]:
    return [line for line in lines if not _OVERLAY.search(line.strip())]


# -- the background job ------------------------------------------------------------------------------------------
def _next_event() -> Optional[Event]:
    """The newest alert photo that was not looked at yet (or was by an earlier model), in a shop that wants it."""
    return (db.session.query(Event).join(Organization, Organization.id == Event.organization_id)
            .outerjoin(EventPicture, EventPicture.event_id == Event.id)
            .filter(Organization.picture_search_enabled.is_(True), Event.snapshot_path.isnot(None),
                    (EventPicture.id.is_(None)) | (EventPicture.model != picture_index.MODEL_NAME))
            .order_by(Event.id.desc()).first())


def _look(path: str) -> tuple[Optional[bytes], list[str]]:
    """The vectors and text of a stored photo; (None, []) when it cannot be opened."""
    try:
        data = current_app.config["STORAGE"].read_media(path, current_app.config.get("FERNET_KEY", ""))
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except Exception as exc:  # deleted meanwhile, damaged, or sealed with another key
        logger.warning("Alert photo could not be opened for searching: %s", type(exc).__name__)
        return None, []
    if img is None:
        return None, []
    model = _get_model()
    vectors = model.picture_vectors(img).astype("<f2").tobytes()
    return vectors, _useful([r["text"] for r in model.read_text(img)])


def index_next() -> bool:
    """Look at one photo. False when there is nothing to do."""
    evt = _next_event()
    if evt is None:
        return False
    event_id, org_id, path = evt.id, evt.organization_id, evt.snapshot_path
    # An alert made by a rule shows the same photo as the event behind it
    twin = (db.session.query(EventPicture).join(Event, Event.id == EventPicture.event_id)
            .filter(Event.organization_id == org_id, Event.snapshot_path == path, Event.id != event_id,
                    EventPicture.model == picture_index.MODEL_NAME).first())
    if twin is not None:
        vectors, lines = twin.vectors, twin.text_read.split("\n")
        db.session.rollback()
    else:
        db.session.rollback()  # no open transaction while the models work
        vectors, lines = _look(path)
    # Now look again: the owner may have turned this off, or deleted the photo, while the models were busy
    org = db.session.query(Organization).filter_by(id=org_id).with_for_update().populate_existing().first()
    evt = db.session.query(Event).filter_by(id=event_id).with_for_update().populate_existing().first()
    if org is None or not org.picture_search_enabled or evt is None or evt.snapshot_path != path:
        db.session.rollback()
        return True
    if not org.plate_reading_enabled:
        lines = without_plates(lines)
    db.session.query(EventPicture).filter_by(event_id=event_id).delete()
    db.session.add(EventPicture(organization_id=org_id, event_id=event_id, model=picture_index.MODEL_NAME, vectors=vectors,
                                text_read="\n".join(lines)[:8000]))
    try:
        db.session.commit()
    except IntegrityError:  # the event itself was deleted
        db.session.rollback()
    return True


def run(app: Flask, seconds: float = RUN_SECONDS) -> int:
    """The job: look at waiting photos, newest first, for up to ``seconds``. Returns how many."""
    done = 0
    with app.app_context():
        if not installed():
            return 0
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end and index_next():
                done += 1
        except Exception:  # the next run tries again; alerts and everything else go on
            db.session.rollback()
            logger.exception("Looking at alert photos stopped")
        if not done:
            _rest()
    return done


def schedule(bg_scheduler: Any, app: Flask) -> None:
    bg_scheduler.add_job(func=run, args=[app], trigger="interval", seconds=5, id="picture_index", name="picture_index", replace_existing=True,
                         max_instances=1, coalesce=True, next_run_time=datetime.now() + timedelta(seconds=20))
    logging.getLogger("apscheduler.scheduler").addFilter(  # a run longer than 5 seconds is normal
        lambda r: "picture_index" not in r.getMessage())


# -- switching and deleting --------------------------------------------------------------------------------------
def switch(org_id: int, enabled: bool) -> None:
    org = db.session.query(Organization).filter_by(id=org_id).with_for_update().populate_existing().one()
    org.picture_search_enabled = enabled
    if not enabled:
        db.session.query(EventPicture).filter_by(organization_id=org_id).delete()


def forget_deleted(org_id: int) -> int:
    """Drop what was worked out from photos that no longer exist."""
    db.session.flush()
    gone = db.select(Event.id).where(Event.organization_id == org_id, Event.snapshot_path.is_(None))
    return (db.session.query(EventPicture).filter(EventPicture.organization_id == org_id, EventPicture.event_id.in_(gone))
            .delete(synchronize_session=False))


def forget_plates(org_id: int) -> None:
    for row in db.session.query(EventPicture).filter(EventPicture.organization_id == org_id, EventPicture.text_read != ""):
        row.text_read = "\n".join(without_plates(row.text_read.split("\n")))


def status(org_id: int, camera_scope: Optional[list[int]] = None) -> dict[str, Any]:
    org = db.session.get(Organization, org_id)
    photos = db.session.query(Event.id).filter(Event.organization_id == org_id, Event.snapshot_path.isnot(None))
    ready = (db.session.query(EventPicture.id).join(Event, Event.id == EventPicture.event_id)
             .filter(EventPicture.organization_id == org_id, EventPicture.model == picture_index.MODEL_NAME,
                     Event.snapshot_path.isnot(None)))
    if camera_scope is not None:
        photos, ready = (q.filter(Event.camera_id.in_(camera_scope or [-1])) for q in (photos, ready))
    total, done = photos.count(), ready.count()
    return {"installed": installed(), "enabled": bool(org.picture_search_enabled), "photos": total, "ready": done,
            "waiting": max(0, total - done) if org.picture_search_enabled else 0}


# -- searching ---------------------------------------------------------------------------------------------------
_LEAD = re.compile(r"^(?:please |can you |show me |show |find me |find |search for |search |look for |give me |get me |any |all |"
                   r"photos? (?:of|with) |pictures? (?:of|with) |is there |was there |were there |are there )+", re.I)
_DANGLING = re.compile(r"(?:\s+(?:at|on|in|from|near|by|the|of|during|around|between|and))+$", re.I)


def read_question(question: str, org_id: int, camera_scope: Optional[list[int]], now_utc: Optional[datetime] = None) -> dict[str, Any]:
    """Split a question into when, which camera, and what to look for in the photos."""
    from backend.app import smart_search
    from backend.app.alerts import org_zone

    zone = org_zone(db.session.get(Organization, org_id))
    now = (now_utc or datetime.now(timezone.utc)).replace(tzinfo=timezone.utc).astimezone(zone)
    text, start, end, labels = smart_search.parse_time(" " + question.strip().lower() + " ", now)
    chips = [{"kind": "time", "label": ", ".join(labels) + f" ({start:%d %b %H:%M} to {end:%d %b %H:%M})"}] if start is not None else []
    cams = Camera.query.filter_by(organization_id=org_id).all()
    if camera_scope is not None:
        cams = [c for c in cams if c.id in camera_scope]
    # Only a camera's whole name counts: "red car" must not become the camera "Car park"
    named = [c for c in cams if len(c.name.strip()) >= 3 and re.search(rf"(?<!\w){re.escape(c.name.strip().lower())}(?!\w)", text)]
    if named:
        longest = max(len(c.name.strip()) for c in named)
        named = [c for c in named if len(c.name.strip()) == longest]
        text = re.sub(rf"(?<!\w){re.escape(named[0].name.strip().lower())}(?!\w)", " ", text)
        chips.append({"kind": "camera", "label": "Camera " + named[0].name})
    words = _LEAD.sub("", re.sub(r"\s+", " ", text).strip(" ?.!,"))
    words = _DANGLING.sub("", words).strip(" ?.!,")
    utc = [t.astimezone(timezone.utc).replace(tzinfo=None) if t is not None else None for t in (start, end)]
    return {"words": words, "start": utc[0], "end": utc[1], "camera_ids": [c.id for c in named], "chips": chips}


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _nearly(a: str, b: str) -> bool:
    """The same word, or one wrong letter in a word of six or more: reading small text goes wrong now and then."""
    if a == b:
        return True
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:]


def _text_fit(words: list[str], text_read: str) -> Optional[str]:
    """The lines of text that hold every word of the question, or None."""
    if not text_read or not words:
        return None
    lines = text_read.split("\n")
    hits: list[str] = []
    for word in words:
        found = [ln for ln in lines if (len(word) >= 4 and word in _letters(ln)) or any(_nearly(word, _letters(w)) for w in ln.split())]
        if not found:
            return None
        hits += [ln for ln in found if ln not in hits]
    return " / ".join(hits)[:200]


def search(question: str, org_id: int, camera_scope: Optional[list[int]] = None, now_utc: Optional[datetime] = None) -> dict[str, Any]:
    """Photos that fit, best first: the ones with the words written in them, then the ones that look like it.
    ``camera_scope``: the cameras a branch-limited login may see (None = all)."""
    from backend.app.smart_search import STOP, label_for

    org = db.session.get(Organization, org_id)
    ask = read_question(question, org_id, camera_scope, now_utc)
    out: dict[str, Any] = {"query": question, "words": ask["words"], "chips": ask["chips"], "checked": 0, "capped": False, "events": []}
    if not org.picture_search_enabled or not installed() or not ask["words"]:
        return out
    if not org.plate_reading_enabled and _plate_like(ask["words"]):
        return out
    q = (db.session.query(EventPicture.event_id, EventPicture.vectors, EventPicture.text_read)
         .join(Event, Event.id == EventPicture.event_id)
         .filter(EventPicture.organization_id == org_id, Event.organization_id == org_id, Event.snapshot_path.isnot(None),
                 EventPicture.model == picture_index.MODEL_NAME))
    if camera_scope is not None:
        q = q.filter(Event.camera_id.in_(camera_scope or [-1]))
    if ask["camera_ids"]:
        q = q.filter(Event.camera_id.in_(ask["camera_ids"]))
    if ask["start"] is not None:
        q = q.filter(Event.occurred_at >= ask["start"])
    if ask["end"] is not None:
        q = q.filter(Event.occurred_at < ask["end"])
    want = _get_model().words_vector(to_english(ask["words"]))
    written = [w for w in map(_letters, ask["words"].split()) if len(w) >= 3 and w not in STOP]
    fits: list[tuple[int, float]] = []
    texts: dict[int, str] = {}
    last = None
    while out["checked"] < MAX_PHOTOS:  # a thousand at a time, so that a large shop does not fill the memory
        page = (q if last is None else q.filter(EventPicture.event_id < last)).order_by(EventPicture.event_id.desc()).limit(1000).all()
        if not page:
            break
        last = page[-1][0]
        out["checked"] += len(page)
        seen = [(eid, np.frombuffer(v, "<f2").reshape(-1, picture_index.DIM)) for eid, v, _ in page if v]
        if seen:
            counts = [len(v) for _, v in seen]
            scores = np.concatenate([v for _, v in seen]).astype(np.float32) @ want
            best = np.maximum.reduceat(scores, np.cumsum([0, *counts[:-1]]))
            fits += [(eid, float(s)) for (eid, _), s in zip(seen, best) if s >= MIN_FIT]
        for eid, _, text in page:
            found = _text_fit(written, text)
            if found:
                texts[eid] = found
    out["capped"] = out["checked"] >= MAX_PHOTOS
    top = max((s for _, s in fits), default=0.0)
    order = sorted(texts, reverse=True) + [eid for eid, s in sorted(fits, key=lambda x: -x[1]) if s >= MIN_SHARE * top and eid not in texts]
    events = {e.id: e for e in Event.query.filter(Event.organization_id == org_id, Event.id.in_(order[:MAX_RESULTS * 4] or [-1]))}
    paths: set[str] = set()
    for eid in order:
        e = events.get(eid)
        if e is None or e.snapshot_path in paths:  # an alert and the event behind it share one photo
            continue
        paths.add(e.snapshot_path)
        out["events"].append({**e.to_dict(), "label": label_for(e.type), "text_found": texts.get(eid)})
        if len(out["events"]) == MAX_RESULTS:
            break
    return out
