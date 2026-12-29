"""Credential encryption and RTSP URL masking utilities."""

import re
from urllib.parse import quote, urlparse, urlunparse

# Many unbranded DVRs carry the login inside the stream path: /user=admin&password=x&channel=1&stream=0.sdp
_PATH_SECRET_RX = re.compile(r"(?i)((?:password|passwd|pwd|pass)=).*?(?=&|_channel=|_stream=|$)")


def encrypt_secret(plaintext: str, fernet_key: str) -> str:
    """Encrypt a plaintext string using Fernet symmetric encryption."""
    from cryptography.fernet import Fernet  # lazy: the edge agent only needs mask_rtsp_url
    if not fernet_key:
        raise ValueError("FERNET_KEY must be configured")
    f = Fernet(fernet_key.encode("utf-8"))
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, fernet_key: str) -> str:
    """Decrypt a Fernet-encrypted string."""
    from cryptography.fernet import Fernet, InvalidToken
    if not fernet_key:
        raise ValueError("FERNET_KEY must be configured")
    f = Fernet(fernet_key.encode("utf-8"))
    try:
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid FERNET_KEY or corrupted encrypted credential") from exc


def mask_path_secrets(path: str) -> str:
    """Hide a password written inside a stream path or query string."""
    return _PATH_SECRET_RX.sub(r"\1****", path)


def mask_rtsp_url(rtsp_url: str) -> str:
    """Redact any password in an RTSP URL so it is safe for APIs and logs."""
    try:
        parsed = urlparse(rtsp_url)
    except Exception:
        return "rtsp://***"

    if parsed.password is None and parsed.username is None:
        return mask_path_secrets(rtsp_url)

    host = parsed.hostname or ""
    port_part = f":{parsed.port}" if parsed.port else ""
    if parsed.username is not None:
        user_part = f"{parsed.username}:****@" if parsed.password is not None else f"{parsed.username}@"
    else:
        user_part = ""

    netloc = f"{user_part}{host}{port_part}"
    return mask_path_secrets(urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)))


def build_rtsp_url(
    ip: str,
    path: str,
    username: str = "",
    password: str = "",
    port: int = 554,
    scheme: str = "rtsp",
) -> str:
    """Construct a properly escaped RTSP URL from components."""
    clean_path = path if path.startswith("/") else f"/{path}"
    if username and password:
        creds = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    elif username:
        creds = f"{quote(username, safe='')}@"
    else:
        creds = ""
    return f"{scheme}://{creds}{ip}:{port}{clean_path}"
