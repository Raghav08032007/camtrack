"""S3-style storage abstraction with a local filesystem backend."""

from abc import ABC, abstractmethod
from pathlib import Path


class StorageBackend(ABC):
    """Abstract storage interface so local disk can be swapped for S3/R2 later."""

    @abstractmethod
    def save_bytes(self, key: str, data: bytes) -> str:
        """Persist bytes under `key` and return the stored key."""

    @abstractmethod
    def get_path(self, key: str) -> Path:
        """Return local Path if available."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Check whether `key` exists."""


class LocalStorageBackend(StorageBackend):
    """Local disk storage under a configurable root directory."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        clean = key.replace("\\", "/")
        if clean.startswith("/") or any(p in ("", ".", "..") for p in clean.split("/")) or ":" in clean:
            raise ValueError("Invalid storage key")
        target = (self.root / clean).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        return target

    def save_bytes(self, key: str, data: bytes) -> str:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            fh.write(data)
        return key.lstrip("/\\").replace("\\", "/")

    def get_path(self, key: str) -> Path:
        return self._safe_path(key)

    def exists(self, key: str) -> bool:
        return self._safe_path(key).is_file()

    def save_encrypted_bytes(self, key: str, data: bytes, fernet_key: str) -> str:
        from cryptography.fernet import Fernet

        token = Fernet(fernet_key.encode("utf-8") if isinstance(fernet_key, str) else fernet_key).encrypt(data)
        return self.save_bytes(key, token)

    def read_media(self, key: str, fernet_key: str) -> bytes:
        """A stored file's contents; files saved encrypted (*.enc) are decrypted with the server key."""
        if key.endswith(".enc"):
            return self.read_decrypted_bytes(key, fernet_key)
        return self._safe_path(key).read_bytes()

    def read_decrypted_bytes(self, key: str, fernet_key: str) -> bytes:
        from cryptography.fernet import Fernet

        raw = self._safe_path(key).read_bytes()
        return Fernet(fernet_key.encode("utf-8") if isinstance(fernet_key, str) else fernet_key).decrypt(raw)

    def enforce_retention(
        self, prefix: str, max_bytes: int, retention_days: int, now_ts: float | None = None
    ) -> dict[str, int]:
        """Delete files older than retention_days and evict oldest files if usage exceeds max_bytes."""
        import time

        target_dir = self._safe_path(prefix.strip("/\\"))
        if not target_dir.exists():
            return {"deleted_files": 0, "freed_bytes": 0, "remaining_bytes": 0}

        now = now_ts if now_ts is not None else time.time()
        cutoff = now - max(1, retention_days) * 86400.0
        files = [
            (p.stat().st_mtime, p.stat().st_size, p)
            for p in target_dir.rglob("*")
            if p.is_file()
        ]
        files.sort(key=lambda item: item[0])  # oldest first

        deleted_files = 0
        freed_bytes = 0
        kept: list[tuple[float, int, Path]] = []

        for mtime, size, path in files:
            if mtime < cutoff:
                path.unlink(missing_ok=True)
                deleted_files += 1
                freed_bytes += size
            else:
                kept.append((mtime, size, path))

        total_bytes = sum(item[1] for item in kept)
        idx = 0
        while total_bytes > max_bytes and idx < len(kept):
            _, size, path = kept[idx]
            path.unlink(missing_ok=True)
            deleted_files += 1
            freed_bytes += size
            total_bytes -= size
            idx += 1

        return {
            "deleted_files": deleted_files,
            "freed_bytes": freed_bytes,
            "remaining_bytes": max(0, total_bytes),
        }
