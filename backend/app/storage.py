"""S3-style storage abstraction with a local filesystem backend."""

from abc import ABC, abstractmethod
from pathlib import Path
import os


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

    def read_decrypted_bytes(self, key: str, fernet_key: str) -> bytes:
        from cryptography.fernet import Fernet

        raw = self._safe_path(key).read_bytes()
        return Fernet(fernet_key.encode("utf-8") if isinstance(fernet_key, str) else fernet_key).decrypt(raw)
