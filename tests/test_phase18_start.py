"""One-click start: the web pages and the API on one address, and a database that is not ready is never served."""

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import start_local as sl  # noqa: E402


@pytest.fixture()
def web(tmp_path):
    folder = tmp_path / "frontend"
    for name, body in {"dist/index.html": "THE APP", "dist/assets/a.js": "js", "src/App.jsx": "x", "index.html": "x"}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body)
    past = time.time() - 100
    for name in ("src/App.jsx", "index.html"):
        os.utime(folder / name, (past, past))
    return folder


def test_pages_files_and_api_share_one_address(app, web):
    from werkzeug.test import Client

    (web / "secret.txt").write_text("no")
    site = Client(sl.with_web(app, web / "dist"))
    for path in ("/", "/cameras/new", "/events"):
        res = site.get(path)
        assert res.text == "THE APP" and res.headers["Cache-Control"] == "no-cache" and res.headers["X-Frame-Options"] == "DENY"
    assert site.get("/assets/a.js").text == "js"
    for path in ("/missing.js", "/../secret.txt", "/%2e%2e/secret.txt"):
        assert site.get(path).status_code == 404
    assert site.get("/api/health").json == {"status": "ok"}
    assert site.get("/api/nothing").status_code == 404 and "THE APP" not in site.get("/api/nothing").text


def test_web_pages_are_rebuilt_only_when_their_source_changed(web, monkeypatch, capsys):
    assert not sl.web_is_stale(web)
    future = time.time() + 100
    os.utime(web / "src" / "App.jsx", (future, future))
    assert sl.web_is_stale(web)
    monkeypatch.setattr(sl.shutil, "which", lambda name: None)
    sl.build_web(web)  # no Node.js: the older pages still work
    assert "older pages" in capsys.readouterr().out
    (web / "dist" / "index.html").unlink()
    with pytest.raises(sl.StartError, match="Node.js"):
        sl.build_web(web)


def _app(tmp_path, url):
    from cryptography.fernet import Fernet

    from backend.app import create_app

    return create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url, "FERNET_KEY": Fernet.generate_key().decode(), "JWT_SECRET_KEY": "x" * 40,
                       "STORAGE_DIR": str(tmp_path / "storage"), "BACKUP_DIR": str(tmp_path / "backups"), "ENABLE_SCHEDULER": False})


def test_an_older_database_is_backed_up_then_updated(tmp_path, monkeypatch):
    import subprocess

    from sqlalchemy import create_engine, text

    monkeypatch.setenv("SKIP_CREATE_ALL", "1")
    url = f"sqlite:///{(tmp_path / 'c.db').as_posix()}"
    app = _app(tmp_path, url)
    monkeypatch.setenv("FERNET_KEY", app.config["FERNET_KEY"])
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("DATABASE_URL", url)
    subprocess.run([sys.executable, "-m", "flask", "--app", "backend.wsgi:app", "db", "upgrade", "c4d5e6f7a8b9"], cwd=sl.ROOT, check=True, capture_output=True)
    sl.database_step(app)
    assert len(list((tmp_path / "backups").glob("camtrack-*.zip"))) == 1
    engine = create_engine(url)
    with engine.connect() as conn:
        assert "down_alerted_at" in [r[1] for r in conn.execute(text("PRAGMA table_info(cameras)"))]
    sl.database_step(app)
    assert len(list((tmp_path / "backups").glob("camtrack-*.zip"))) == 1  # up to date: nothing to do
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = 'ffffffffffff'"))
    with pytest.raises(sl.StartError, match="newer version"):
        sl.database_step(app)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
    with pytest.raises(sl.StartError, match="Nothing was changed"):
        sl.database_step(app)
    engine.dispose()


def test_a_database_that_does_not_answer_is_said_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("SKIP_CREATE_ALL", "1")
    with pytest.raises(sl.StartError, match="start MySQL"):
        sl.database_step(_app(tmp_path, "mysql+pymysql://u:p@127.0.0.1:1/x"))
