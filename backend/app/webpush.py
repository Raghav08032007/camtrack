"""Phase 4: Web Push without extra dependencies: RFC 8291 message encryption and RFC 8292 VAPID.

Written on the `cryptography` package already used for Fernet, instead of pywebpush (which would force a major
upgrade of `cryptography` and add aiohttp). The encryption is checked against the worked example in RFC 8291
Appendix A (tests/test_phase4_channels.py).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import time
from typing import Optional
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_PLAINTEXT = 3993  # RFC 8291 section 4: 4096-octet body minus header (86), delimiter (1) and tag (16)
RECORD_SIZE = 4096


def b64url_decode(value: str) -> bytes:
    value = "".join(value.split())
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def _public_bytes(key: ec.EllipticCurvePrivateKey | ec.EllipticCurvePublicKey) -> bytes:
    pub = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def private_key_from_b64(value: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(b64url_decode(value), "big"), ec.SECP256R1())


def derive_keys(as_private: ec.EllipticCurvePrivateKey, ua_public: bytes, auth_secret: bytes,
                salt: bytes) -> tuple[bytes, bytes]:
    """RFC 8291 section 3.4: content encryption key (16 octets) and nonce (12 octets)."""
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_key)
    prk_key = _hmac(auth_secret, ecdh_secret)
    key_info = b"WebPush: info\x00" + ua_public + _public_bytes(as_private)
    ikm = _hmac(prk_key, key_info + b"\x01")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    return cek, nonce


def encrypt(plaintext: bytes, ua_public_b64: str, auth_b64: str,
            as_private: Optional[ec.EllipticCurvePrivateKey] = None, salt: Optional[bytes] = None) -> bytes:
    """One aes128gcm record (RFC 8188 header + ciphertext) for a browser's push subscription keys.
    A fresh sender key and salt are used for every message unless given (the RFC example fixes both)."""
    if len(plaintext) > MAX_PLAINTEXT:
        raise ValueError(f"push payload over {MAX_PLAINTEXT} bytes")
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    ua_public = b64url_decode(ua_public_b64)
    cek, nonce = derive_keys(as_private, ua_public, b64url_decode(auth_b64), salt)
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)  # 0x02: last (and only) record
    keyid = _public_bytes(as_private)
    header = salt + struct.pack("!IB", RECORD_SIZE, len(keyid)) + keyid
    return header + ciphertext


def vapid_header(endpoint: str, vapid_private_b64: str, subject: str, now: Optional[float] = None) -> str:
    """RFC 8292 Authorization header: an ES256 JWT for the push service's origin, and the public key."""
    key = private_key_from_b64(vapid_private_b64)
    parts = urlparse(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    signing_input = (b64url_encode(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
                     + "." + b64url_encode(json.dumps(claims, separators=(",", ":")).encode()))
    der = key.sign(signing_input.encode("ascii"), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"vapid t={signing_input}.{b64url_encode(signature)}, k={b64url_encode(_public_bytes(key))}"


def vapid_public_key(vapid_private_b64: str) -> str:
    """The applicationServerKey a browser needs to subscribe (base64url, uncompressed point)."""
    return b64url_encode(_public_bytes(private_key_from_b64(vapid_private_b64)))


def new_vapid_private_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64url_encode(key.private_numbers().private_value.to_bytes(32, "big"))
