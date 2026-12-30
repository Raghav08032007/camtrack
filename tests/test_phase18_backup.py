"""Backups: everything comes back exactly, damage and the wrong key are noticed, and nothing existing is overwritten."""

import json
import os
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text

from backend.app import backup as bk

KEY = Fernet.generate_key().decode()
ROOT = Path(__file__).resolve().parents[1]
ODD = "தமிழ் हिन्दी \u2028 line\nbreak 'quote' :colon 😀"


@pytest.fixture(scope="module")
def migrated(tmp_path_factory):
    """A database made by the real migrations, the only kind a restore can rebuild."""
    import subprocess
    import sys

    path = tmp_path_factory.mktemp("db") / "live.db"
    url = f"sqlite:///{path.as_posix()}"
    env = {**os.environ, "DATABASE_URL": url, "FERNET_KEY": KEY, "JWT_SECRET_KEY": "x" * 40, "SKIP_CREATE_ALL": "1", "ENABLE_SCHEDULER": "false"}
    done = subprocess.run([sys.executable, "-m", "flask", "--app", "backend.wsgi:app", "db", "upgrade"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-500:]
    return path


@pytest.fixture()
def server(migrated, tmp_path, monkeypatch):
    import shutil

    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 40)
    live = tmp_path / "live.db"
    shutil.copy(migrated, live)
    engine = create_engine(f"sqlite:///{live.as_posix()}")
    storage = tmp_path / "storage"
    (storage / "org_1").mkdir(parents=True)
    (storage / "org_1" / "clip.webm.enc").write_bytes(Fernet(KEY).encrypt(b"clip"))
    (storage / "org_1" / "plain.jpg").write_bytes(b"picture of the till")
    with engine.begin() as conn:
        needed = {r[1]: 1 for r in conn.execute(text("PRAGMA table_info(organizations)")) if r[3]}
        for i in range(1, 5):
            row = {**needed, "id": i, "name": f"{ODD} {i}", "created_at": "2026-12-01 10:00:00.123456"}
            conn.execute(text(f"INSERT INTO organizations ({', '.join(row)}) VALUES ({', '.join(':' + c for c in row)})"), row)
    yield engine, storage, tmp_path / "backups"
    engine.dispose()


def make(server, **kw):
    engine, storage, folder = server
    return bk.make_backup(engine, storage, folder, KEY, **kw)


def rows(url, sql="SELECT id, name, created_at FROM organizations ORDER BY id"):
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql))]
    finally:
        engine.dispose()


def test_everything_comes_back_exactly(server, tmp_path, monkeypatch):
    monkeypatch.setattr(bk, "CHUNK_ROWS", 3)  # 4 rows: more than one part
    path = make(server)
    url = f"sqlite:///{(tmp_path / 'new.db').as_posix()}"
    info = bk.restore_backup(path, KEY, url, tmp_path / "new_storage")
    assert info["tables"]["organizations"]["rows"] == 4
    assert rows(url) == rows(str(server[0].url)) and rows(url)[0][1] == f"{ODD} 1"
    for name in ("clip.webm.enc", "plain.jpg"):
        assert (tmp_path / "new_storage" / "org_1" / name).read_bytes() == (server[1] / "org_1" / name).read_bytes()


def test_nothing_readable_is_left_in_a_backup(server):
    path = make(server)
    blob = path.read_bytes() + b"".join(p.read_bytes() for p in server[2].rglob("media/*/*"))
    assert b"picture of the till" not in blob and "हिन्दी".encode() not in blob and KEY.encode() not in blob


def test_wrong_key_and_damage_are_noticed(server):
    path = make(server)
    with pytest.raises(bk.BackupError, match="different FERNET_KEY"):
        bk.check_backup(path, Fernet.generate_key().decode())
    media = next(p for p in server[2].rglob("media/*/*"))
    good = media.read_bytes()
    media.write_bytes(good[:-3] + b"xxx")
    with pytest.raises(bk.BackupError, match="damaged"):
        bk.check_backup(path, KEY)
    media.write_bytes(good)
    bk.check_backup(path, KEY)
    with zipfile.ZipFile(path) as zf:
        parts = {n: zf.read(n) for n in zf.namelist()}
    empty = dict(parts, **{"tables/organizations": b""})  # a whole table lost, but every remaining part valid
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in empty.items():
            zf.writestr(name, data)
    with pytest.raises(bk.BackupError, match="organizations"):
        bk.check_backup(path, KEY)
    path.write_bytes(path.read_bytes()[:200])
    with pytest.raises(bk.BackupError):
        bk.check_backup(path, KEY)


def test_restore_never_touches_existing_data(server, tmp_path):
    path = make(server)
    before = rows(str(server[0].url))
    with pytest.raises(bk.BackupError, match="not empty"):
        bk.restore_backup(path, KEY, str(server[0].url), tmp_path / "s")
    assert rows(str(server[0].url)) == before
    other = tmp_path / "s" / "org_1" / "plain.jpg"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"another picture")
    url = f"sqlite:///{(tmp_path / 'n.db').as_posix()}"
    with pytest.raises(bk.BackupError, match="already exists"):
        bk.restore_backup(path, KEY, url, tmp_path / "s")
    assert other.read_bytes() == b"another picture" and rows(url, "SELECT name FROM sqlite_master") == []


def test_a_backup_cannot_write_outside_the_storage_folder(server, tmp_path):
    path = make(server)
    with zipfile.ZipFile(path) as zf:
        parts = {n: zf.read(n) for n in zf.namelist()}
    manifest = json.loads(parts["manifest.json"])
    manifest["media"][0]["path"] = "../../evil.txt"
    parts["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    with pytest.raises(bk.BackupError, match="outside"):
        bk.restore_backup(path, KEY, f"sqlite:///{(tmp_path / 'n.db').as_posix()}", tmp_path / "a" / "b")


def test_daily_backups_copy_only_new_files_and_forget_deleted_footage(server, monkeypatch):
    start = bk._now()
    clock = {"now": start}
    monkeypatch.setattr(bk, "_now", lambda: clock["now"])
    first = make(server)
    copied = {p.name: p.stat().st_mtime_ns for p in server[2].rglob("media/*/*")}
    clock["now"] = start + timedelta(days=1)
    second = make(server)
    assert {p.name: p.stat().st_mtime_ns for p in server[2].rglob("media/*/*")} == copied and len(copied) == 2
    (server[1] / "org_1" / "plain.jpg").unlink()  # the owner had it deleted
    clock["now"] = start + timedelta(days=10)
    make(server)
    assert len(list(server[2].rglob("media/*/*"))) == 2  # still in the first two backups
    bk.check_backup(first, KEY)
    clock["now"] = start + timedelta(days=16)
    last = make(server)
    assert not first.exists() and not second.exists() and last.exists()
    assert len(list(server[2].rglob("media/*/*"))) == 1
    bk.check_backup(last, KEY)


def test_a_failed_backup_leaves_the_old_ones(server, monkeypatch):
    start = bk._now()
    monkeypatch.setattr(bk, "_now", lambda: start - timedelta(days=30))
    old = make(server)
    monkeypatch.setattr(bk, "_now", lambda: start)
    with monkeypatch.context() as m:
        m.setattr(bk, "_stored_chunks", lambda *a: iter([b"wrong\n"]))  # what was written cannot be read back
        with pytest.raises(bk.BackupError):
            make(server)
    assert bk.backups(server[2]) == [old] and not list(server[2].glob("*.part"))
    bk.check_backup(old, KEY)


def test_changed_file_and_changed_key_are_copied_again(server):
    make(server)
    (server[1] / "org_1" / "plain.jpg").write_bytes(b"a newer picture of the till")
    bk.check_backup(make(server), KEY)
    new_key = Fernet.generate_key().decode()
    path = bk.make_backup(server[0], server[1], server[2], new_key)
    bk.check_backup(path, new_key)


def test_only_one_at_a_time_and_never_inside_storage(server):
    server[2].mkdir()
    with bk._lock(server[2]):
        with pytest.raises(bk.BackupError, match="Another backup"):
            make(server)
    make(server)
    with pytest.raises(bk.BackupError, match="inside"):
        bk.make_backup(server[0], server[1], server[1] / "b", KEY)


def test_daily_job_runs_once_a_day_and_records_a_failure(app, tmp_path, monkeypatch):
    app.config.update(BACKUP_DIR=str(tmp_path / "b"), BACKUP_KEEP_DAYS=14)
    assert bk.backup_if_due(app) is not None
    assert bk.backup_if_due(app) is None
    now = bk._now()
    monkeypatch.setattr(bk, "_now", lambda: now + timedelta(hours=25))
    with monkeypatch.context() as m:
        m.setattr(bk, "make_backup", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
        assert bk.backup_if_due(app) is None
    assert "disk full" in bk.status(app)["last_error"]
    assert bk.backup_if_due(app) is not None
    assert bk.status(app)["last_error"] is None and bk.status(app)["count"] == 2
