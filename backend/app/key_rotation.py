"""Re-encrypt every Fernet-protected secret with a new key.

Covers: camera stream URLs, Telegram bot tokens (alert channel config), pending edge command
payloads/results, webhook signing secrets (Phase 11), MFA secrets (Phase 12; a secret still stored in plain text
from before Phase 12 is encrypted with the new key), and encrypted clip/snapshot files (*.enc) in STORAGE_DIR.

Safe to re-run: values are decrypted with MultiFernet([new, old]) and written with the new key,
so a run interrupted half-way can simply be repeated. Keys are never printed or logged.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from backend.app.extensions import db
from backend.app.models import AlertChannel, Camera, EdgeCommand, User, WebhookEndpoint


def _rotator(old_key: str, new_key: str) -> tuple[MultiFernet, Fernet]:
    new = Fernet(new_key.encode())
    return MultiFernet([new, Fernet(old_key.encode())]), new


def _reencrypt(token: str, multi: MultiFernet, new: Fernet) -> str:
    return new.encrypt(multi.decrypt(token.encode())).decode()


def rotate_keys(old_key: str, new_key: str, storage_dir: str | None, apply: bool = False) -> dict[str, Any]:
    """Must run inside an app context. Returns counts; writes only when apply=True."""
    if old_key == new_key:
        raise ValueError("New key must differ from the old key")
    multi, new = _rotator(old_key, new_key)
    report: dict[str, Any] = {"cameras": 0, "telegram_tokens": 0, "edge_commands": 0, "webhook_secrets": 0,
                              "mfa_secrets": 0, "files": 0, "errors": []}

    for cam in Camera.query.all():
        try:
            cam.rtsp_url_encrypted = _reencrypt(cam.rtsp_url_encrypted, multi, new)
            report["cameras"] += 1
        except InvalidToken:
            report["errors"].append(f"camera #{cam.id}: cannot decrypt with old or new key")

    for ch in AlertChannel.query.all():
        cfg = dict(ch.config_json or {})
        if cfg.get("bot_token_encrypted"):
            try:
                cfg["bot_token_encrypted"] = _reencrypt(cfg["bot_token_encrypted"], multi, new)
                ch.config_json = cfg
                report["telegram_tokens"] += 1
            except InvalidToken:
                report["errors"].append(f"alert channel #{ch.id}: cannot decrypt")

    for cmd in EdgeCommand.query.all():
        changed = False
        for attr in ("payload_encrypted", "result_secret_encrypted"):
            val = getattr(cmd, attr)
            if val:
                try:
                    setattr(cmd, attr, _reencrypt(val, multi, new))
                    changed = True
                except InvalidToken:
                    report["errors"].append(f"edge command #{cmd.id}.{attr}: cannot decrypt")
        report["edge_commands"] += int(changed)

    for hook in WebhookEndpoint.query.all():
        try:
            hook.secret_encrypted = _reencrypt(hook.secret_encrypted, multi, new)
            report["webhook_secrets"] += 1
        except InvalidToken:
            report["errors"].append(f"webhook #{hook.id}: cannot decrypt")

    for user in User.query.filter(User.mfa_secret.isnot(None)).all():
        try:
            if user.mfa_secret.startswith("gAAAA"):
                user.mfa_secret = _reencrypt(user.mfa_secret, multi, new)
            else:  # stored before Phase 12 in plain text
                user.mfa_secret = new.encrypt(user.mfa_secret.encode()).decode()
            report["mfa_secrets"] += 1
        except InvalidToken:
            report["errors"].append(f"user #{user.id} MFA secret: cannot decrypt")

    staged: list[tuple[Path, Path]] = []
    if storage_dir and Path(storage_dir).is_dir():
        for path in Path(storage_dir).rglob("*.enc"):
            try:
                data = new.encrypt(multi.decrypt(path.read_bytes()))
            except InvalidToken:
                report["errors"].append(f"file {path.name}: cannot decrypt")
                continue
            report["files"] += 1
            if apply:
                tmp = path.with_suffix(path.suffix + ".rotating")
                tmp.write_bytes(data)
                staged.append((tmp, path))

    if report["errors"]:
        db.session.rollback()
        for tmp, _ in staged:
            tmp.unlink(missing_ok=True)
        report["applied"] = False
        return report
    if apply:
        db.session.commit()
        for tmp, path in staged:
            os.replace(tmp, path)
    else:
        db.session.rollback()
    report["applied"] = apply
    return report


def replace_env_key(env_path: str, new_key: str) -> None:
    """Swap FERNET_KEY in a .env file (other lines untouched)."""
    p = Path(env_path)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    out, found = [], False
    for line in lines:
        if line.strip().startswith("FERNET_KEY="):
            out.append(f"FERNET_KEY={new_key}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"FERNET_KEY={new_key}")
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
