"""Backups of the whole server: every database table plus the stored photos and clips. No outside program is needed.

A backup is one file, ``camtrack-YYYYMMDD-HHMMSS.zip``, with a readable ``manifest.json`` and one encrypted part per
table. Photos and clips go once each into ``media/`` next to it, so a daily backup copies only the new ones.

- Everything is encrypted with the server's FERNET_KEY (stored clips already are). The key is NOT in the backup: without
  a copy of the key kept somewhere else, a backup cannot be restored.
- A backup counts only after it was read back and matched. Only then are older ones deleted (BACKUP_KEEP_DAYS), which is
  also how long footage deleted by an owner can still sit in a backup.
- Restoring never touches a database that holds tables. ``scripts/backup.py drill`` proves a backup restores.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator, Optional

from cryptography.fernet import Fernet, InvalidToken
from flask import Flask
from sqlalchemy import MetaData, column, create_engine, inspect, literal_column, select, table, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.schema import CreateSchema, DropSchema

ROOT = Path(__file__).resolve().parents[2]
NAME = "camtrack-%Y%m%d-%H%M%S"
FORMAT = 1
CHUNK_ROWS = 2000
NOT_KEPT = {"event_pictures"}  # large, and made again from the photos after a restore (picture_search.py)
logger = logging.getLogger("camtrack.backup")


class BackupError(Exception):
    """A problem in words for whoever runs the server."""


def _key_id(key: str) -> str:
    """Tells keys apart without giving anything away about them."""
    return hashlib.sha256(b"camtrack-backup:" + key.encode()).hexdigest()[:12]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


@contextmanager
def _lock(folder: Path) -> Iterator[None]:
    """One backup or clean-up at a time; the system frees the lock if the program dies."""
    with open(folder / "backup.lock", "a+b") as fh:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise BackupError("Another backup is running. Try again in a few minutes.") from None
        try:
            yield
        finally:
            if os.name == "nt":
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


# -- rows -------------------------------------------------------------------------------------------------------
def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": base64.b64encode(bytes(value)).decode()}
    if isinstance(value, Decimal):
        return {"$decimal": str(value)}
    return str(value)  # date, datetime and time, the way both databases write them


def _raw(value: Any) -> Any:
    if isinstance(value, dict):
        return base64.b64decode(value["$bytes"]) if "$bytes" in value else Decimal(value["$decimal"])
    return value


def _tables(engine: Engine) -> MetaData:
    meta = MetaData()
    meta.reflect(engine)
    return meta


def _chunks(conn: Connection, source: Any, names: list[str]) -> Iterator[bytes]:
    """The columns of a table as JSON lines, in key order, a few thousand rows at a time. The columns are read without a
    type, so values come as the database driver gives them."""
    cols = []
    for name in names:
        col = source.columns[name]
        # MySQL shows a FLOAT rounded to 6 digits; as a double it is exact
        exact = conn.dialect.name == "mysql" and type(col.type).__name__ == "FLOAT"
        cols.append(column(name) + literal_column("0e0") if exact else column(name))
    order = [column(c.name) for c in (source.primary_key.columns or source.columns)]
    result = conn.execution_options(stream_results=True).execute(select(*cols).select_from(table(source.name)).order_by(*order))
    while rows := result.fetchmany(CHUNK_ROWS):
        yield "".join(json.dumps([_plain(v) for v in row], ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows).encode()


def _digest(chunks: Iterator[bytes]) -> tuple[int, str]:
    rows, sha = 0, hashlib.sha256()
    for data in chunks:
        rows += data.count(b"\n")
        sha.update(data)
    return rows, sha.hexdigest()


def _stored_chunks(zf: zipfile.ZipFile, table: str, key: str) -> Iterator[bytes]:
    box = Fernet(key)
    with zf.open(f"tables/{table}") as fh:
        for line in fh:
            yield gzip.decompress(box.decrypt(line.strip()))


# -- making one -------------------------------------------------------------------------------------------------
def backups(folder: Path) -> list[Path]:
    """Finished backups, newest last."""
    found = []
    for path in folder.glob("camtrack-*.zip"):
        try:
            datetime.strptime(path.stem, NAME)
        except ValueError:
            continue
        found.append(path)
    return sorted(found)


def made_at(path: Path) -> datetime:
    return datetime.strptime(path.stem, NAME)


def read_manifest(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read("manifest.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise BackupError(f"{path.name} is damaged or is not a CamTrack backup ({type(exc).__name__}).") from None
    if manifest.get("format") != FORMAT:
        raise BackupError(f"{path.name} was made by a different version of CamTrack.")
    return manifest


def _media_file(folder: Path, name: str) -> Path:
    return folder / "media" / name[-2:] / name


def _copy_media(storage: Path, folder: Path, key: str, earlier: dict[str, dict]) -> list[dict[str, Any]]:
    out = []
    for path in sorted(p for p in storage.rglob("*") if p.is_file() and not p.is_symlink()):
        rel = path.relative_to(storage).as_posix()
        try:
            stat = path.stat()
            old = earlier.get(rel)
            if old and old["size"] == stat.st_size and old["mtime_ns"] == stat.st_mtime_ns and old["key"] in (None, _key_id(key)) \
                    and _media_file(folder, old["file"]).is_file():
                out.append(old)
                continue
            data = path.read_bytes()
        except FileNotFoundError:
            continue  # deleted by the retention sweep while we were copying
        sha = hashlib.sha256(data).hexdigest()
        sealed = rel.endswith(".enc")  # already encrypted with the server key
        name = sha if sealed else f"{_key_id(key)}-{sha}"  # the same file sealed with another key is another file
        target = _media_file(folder, name)
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f"{name}.{secrets.token_hex(4)}.part")
            part.write_bytes(data if sealed else Fernet(key).encrypt(data))
            os.replace(part, target)
        out.append({"path": rel, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": sha, "file": name,
                    "key": None if sealed else _key_id(key)})
    return out


def make_backup(engine: Engine, storage: Path, folder: Path, key: str, keep_days: int = 14) -> Path:
    """Write a backup, read it back, then delete the ones older than keep_days. Returns the new file."""
    folder, storage = Path(folder).resolve(), Path(storage).resolve()
    if folder == storage or folder.is_relative_to(storage):
        raise BackupError("BACKUP_DIR must not be inside STORAGE_DIR: a backup would copy itself.")
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder):
        for stale in [*folder.glob("camtrack-*.part"), *folder.glob("media/*/*.part")]:
            stale.unlink(missing_ok=True)  # left by a backup that was cut off; nobody else is writing, we hold the lock
        done = backups(folder)
        earlier: dict[str, dict] = {}
        if done:
            try:
                earlier = {m["path"]: m for m in read_manifest(done[-1])["media"]}
            except BackupError:
                pass  # then every file is read again
        now = _now()
        while (final := folder / f"{now.strftime(NAME)}.zip").exists():
            now += timedelta(seconds=1)
        part = final.with_suffix(".part")
        box = Fernet(key)
        try:
            meta = _tables(engine)
            manifest: dict[str, Any] = {"format": FORMAT, "made_at": now.isoformat() + "Z", "database": engine.dialect.name,
                                        "key": _key_id(key), "revision": None, "tables": {}, "media": []}
            with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as zf:
                with engine.connect() as conn:
                    if engine.dialect.name == "mysql":  # one moment in time for every table, without blocking the shop
                        conn.exec_driver_sql("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                        conn.commit()
                        conn.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                    if "alembic_version" in meta.tables:
                        manifest["revision"] = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                    for name in sorted(set(meta.tables) - NOT_KEPT):
                        rows, sha, names = 0, hashlib.sha256(), [c.name for c in meta.tables[name].columns]
                        with zf.open(f"tables/{name}", "w", force_zip64=True) as out:
                            for data in _chunks(conn, meta.tables[name], names):
                                rows += data.count(b"\n")
                                sha.update(data)
                                out.write(box.encrypt(gzip.compress(data)) + b"\n")
                        manifest["tables"][name] = {"columns": names, "rows": rows,
                                                    "sha256": sha.hexdigest()}
                    conn.rollback()
                    if engine.dialect.name == "mysql":
                        conn.invalidate()  # do not hand this session's settings back to the app
                manifest["media"] = _copy_media(storage, folder, key, earlier) if storage.is_dir() else []
                zf.writestr("manifest.json", json.dumps(manifest))
            check_backup(part, key, folder, media_hashes=False)
            os.replace(part, final)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        _prune(folder, now - timedelta(days=max(1, keep_days)), final)
    logger.info("Backup %s: %s rows, %s photos and clips", final.name, sum(t["rows"] for t in manifest["tables"].values()),
                len(manifest["media"]))
    return final


def _prune(folder: Path, before: datetime, newest: Path) -> None:
    for path in backups(folder):
        if path != newest and made_at(path) < before:
            path.unlink()
    try:
        used = {m["file"] for path in backups(folder) for m in read_manifest(path)["media"]}
    except BackupError as exc:
        logger.warning("Old photos and clips were not cleared from the backups: %s", exc)
        return
    for path in (folder / "media").glob("*/*"):
        if path.name not in used:
            path.unlink()


# -- reading one ------------------------------------------------------------------------------------------------
def check_backup(path: Path, key: str, folder: Optional[Path] = None, media_hashes: bool = True) -> dict[str, Any]:
    """Read every part back and compare it with what was written. Raises BackupError."""
    manifest, folder = read_manifest(path), folder or path.parent
    if manifest["key"] != _key_id(key):
        raise BackupError(f"{path.name} was made with a different FERNET_KEY. Use the key the server had on {manifest['made_at'][:10]}.")
    try:
        with zipfile.ZipFile(path) as zf:
            for name, want in manifest["tables"].items():
                if _digest(_stored_chunks(zf, name, key)) != (want["rows"], want["sha256"]):
                    raise BackupError(f"{path.name} is damaged: table {name} does not match.")
    except (InvalidToken, OSError, EOFError, KeyError, zipfile.BadZipFile) as exc:
        raise BackupError(f"{path.name} is damaged ({type(exc).__name__}).") from None
    for item in manifest["media"]:
        if media_hashes:
            _read_media(folder, item, key)
        elif not _media_file(folder, item["file"]).is_file():
            raise BackupError(f"The backup is missing the file {item['path']}.")
    return manifest


def _read_media(folder: Path, item: dict[str, Any], key: str) -> bytes:
    try:
        data = _media_file(folder, item["file"]).read_bytes()
        if item["key"] is not None:
            data = Fernet(key).decrypt(data)
    except (OSError, InvalidToken) as exc:
        raise BackupError(f"The backup's copy of {item['path']} is missing or damaged ({type(exc).__name__}).") from None
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise BackupError(f"The backup's copy of {item['path']} is damaged.")
    return data


def restore_backup(path: Path, key: str, url: str, storage: Optional[Path]) -> dict[str, Any]:
    """Put a backup into an EMPTY database, and its photos and clips into a storage folder (None: only check them)."""
    manifest = check_backup(path, key)
    engine = create_engine(url)
    try:
        if engine.dialect.name != manifest["database"]:
            raise BackupError(f"This backup is from {manifest['database']}; it cannot go into {engine.dialect.name}.")
        if inspect(engine).get_table_names():
            raise BackupError("The target database is not empty. Restore into a new, empty database; nothing was changed.")
        if storage is not None:
            storage = Path(storage).resolve()
            for item in manifest["media"]:
                target = (storage / item["path"]).resolve()
                if not target.is_relative_to(storage):
                    raise BackupError("The backup holds a file path outside the storage folder. Nothing was changed.")
                if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != item["sha256"]:
                    raise BackupError(f"{item['path']} already exists and is different. Use an empty folder; nothing was changed.")
        if not manifest["revision"]:
            raise BackupError("This backup is from a database without migrations and cannot be restored automatically.")
        env = {**os.environ, "DATABASE_URL": url, "FERNET_KEY": key, "SKIP_CREATE_ALL": "1", "ENABLE_SCHEDULER": "false"}
        done = subprocess.run([sys.executable, "-m", "flask", "--app", "backend.wsgi:app", "db", "upgrade", manifest["revision"]],
                              cwd=ROOT, env=env, capture_output=True, text=True)
        if done.returncode:
            raise BackupError("Could not create the tables: " + (done.stderr.strip().splitlines() or ["unknown error"])[-1])
        meta = _tables(engine)
        with engine.connect() as conn, zipfile.ZipFile(path) as zf:
            if engine.dialect.name == "mysql":
                conn.exec_driver_sql("SET SESSION FOREIGN_KEY_CHECKS=0, SESSION sql_mode=CONCAT(@@sql_mode, ',NO_AUTO_VALUE_ON_ZERO')")
            for name, want in manifest["tables"].items():
                if name not in meta.tables or set(want["columns"]) != {c.name for c in meta.tables[name].columns}:
                    raise BackupError(f"This version of CamTrack does not create the table {name} as it was.")
                target_table = table(name, *(column(c) for c in want["columns"]))
                conn.execute(target_table.delete())
                for data in _stored_chunks(zf, name, key):
                    conn.execute(target_table.insert(), [dict(zip(want["columns"], map(_raw, json.loads(line)))) for line in data.splitlines()])
            conn.commit()
            for name, want in manifest["tables"].items():
                if _digest(_chunks(conn, meta.tables[name], want["columns"])) != (want["rows"], want["sha256"]):
                    raise BackupError(f"Table {name} is not the same after restoring. Do not use this database.")
        for item in manifest["media"]:
            if storage is not None:
                target = storage / item["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(_read_media(path.parent, item, key))
    finally:
        engine.dispose()
    return manifest


def drill(path: Path, key: str, url: str) -> dict[str, Any]:
    """Restore into a throwaway database on the same server, compare everything, and drop it again."""
    target = make_url(url)
    if target.get_backend_name() != "mysql":
        raise BackupError("The restore drill needs MySQL.")
    name = f"camtrack_drill_{secrets.token_hex(4)}"
    server = create_engine(target.set(database=None))
    try:
        with server.connect() as conn:
            try:
                conn.execute(CreateSchema(name))
            except Exception:
                raise BackupError("This database login may not create a database, which the drill needs.") from None
        try:
            return restore_backup(path, key, target.set(database=name).render_as_string(hide_password=False), None)
        finally:
            with server.connect() as conn:
                conn.execute(DropSchema(name))  # the one created above, never another
    finally:
        server.dispose()


# -- every day --------------------------------------------------------------------------------------------------
def folder_of(app: Flask) -> Path:
    return Path(app.config["BACKUP_DIR"]).resolve()


def backup_now(app: Flask) -> Path:
    from backend.app.extensions import db

    folder = folder_of(app)
    try:
        with app.app_context():
            made = make_backup(db.engine, Path(app.config["STORAGE_DIR"]), folder, app.config["FERNET_KEY"],
                               int(app.config["BACKUP_KEEP_DAYS"]))
    except Exception as exc:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            note = f"{_now().isoformat()}Z {type(exc).__name__}: {str(exc)[:300]}\n"
            (folder / "last_error.txt").write_text(note, encoding="utf-8")
        except OSError:
            pass
        raise
    (folder / "last_error.txt").unlink(missing_ok=True)
    return made


def backup_if_due(app: Flask) -> Optional[Path]:
    """Hourly job: a backup when the newest one is a day old, so a PC that is off at night still gets one."""
    done = backups(folder_of(app)) if folder_of(app).is_dir() else []
    if done and timedelta(0) <= _now() - made_at(done[-1]) < timedelta(hours=24):
        return None
    try:
        return backup_now(app)
    except Exception:
        logger.exception("The daily backup failed")
        return None


def status(app: Flask) -> dict[str, Any]:
    folder = folder_of(app)
    done = backups(folder) if folder.is_dir() else []
    error = folder / "last_error.txt"
    return {"folder": str(folder), "count": len(done), "newest": made_at(done[-1]).isoformat() + "Z" if done else None,
            "bytes": sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else 0,
            "free_bytes": shutil.disk_usage(folder).free if folder.is_dir() else None,
            "last_error": error.read_text(encoding="utf-8").strip() if error.is_file() else None}


def schedule(bg_scheduler: Any, app: Flask) -> None:
    if app.config.get("BACKUP_ENABLED", True):
        bg_scheduler.add_job(func=backup_if_due, args=[app], trigger="interval", hours=1, id="daily_backup", replace_existing=True,
                             next_run_time=datetime.now() + timedelta(minutes=3))
