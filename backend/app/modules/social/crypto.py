from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from app.core.config import Settings

_TOKEN_PREFIX = "enc:v1:"


def _derive_keys(secret: str) -> tuple[bytes, bytes]:
    enc_key = hashlib.sha256(f"enc:{secret}".encode()).digest()
    mac_key = hashlib.sha256(f"mac:{secret}".encode()).digest()
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks: list[bytes] = []
    counter = 0
    while sum(len(b) for b in blocks) < length:
        counter_bytes = counter.to_bytes(4, "big")
        blocks.append(hmac.new(enc_key, nonce + counter_bytes, hashlib.sha256).digest())
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_token(plaintext: str, settings: Settings) -> str:
    """Encrypt an OAuth token for at-rest storage using authenticated stream encryption."""
    enc_key, mac_key = _derive_keys(settings.jwt_secret_key)
    nonce = secrets.token_bytes(16)
    plain_bytes = plaintext.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(plain_bytes))
    cipher_bytes = bytes(a ^ b for a, b in zip(plain_bytes, stream, strict=True))
    mac = hmac.new(mac_key, nonce + cipher_bytes, hashlib.sha256).digest()
    payload = base64.urlsafe_b64encode(nonce + cipher_bytes + mac).decode("ascii")
    return f"{_TOKEN_PREFIX}{payload}"


def decrypt_token(ciphertext: str, settings: Settings) -> str:
    """Decrypt and verify a stored OAuth token."""
    if not ciphertext.startswith(_TOKEN_PREFIX):
        raise ValueError("Invalid encrypted token format")
    raw = base64.urlsafe_b64decode(ciphertext[len(_TOKEN_PREFIX) :].encode("ascii"))
    if len(raw) < 48:
        raise ValueError("Corrupted encrypted token")
    nonce = raw[:16]
    mac = raw[-32:]
    cipher_bytes = raw[16:-32]
    enc_key, mac_key = _derive_keys(settings.jwt_secret_key)
    expected_mac = hmac.new(mac_key, nonce + cipher_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise ValueError("Unable to verify stored OAuth token")
    stream = _keystream(enc_key, nonce, len(cipher_bytes))
    plain_bytes = bytes(a ^ b for a, b in zip(cipher_bytes, stream, strict=True))
    return plain_bytes.decode("utf-8")
