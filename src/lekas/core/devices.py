"""Paired devices: device tokens and one-time pairing codes. Pure: callers pass the time and the random bytes.

A device token is 256 random bits shown once; only its SHA-256 is kept (a hash of random input needs no salt or
stretching). A pairing code is 8 base32 characters (40 bits), typed on the phone within five minutes. Guessing is
bounded by the attempts rule, not by the size of the code: five wrong attempts kill the code, so a guesser gets five
tries at 2^40 once per code the owner asks for.
"""

import base64
import hashlib
import hmac
from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

CODE_ENTROPY_BYTES = 5  # 40 bits are exactly 8 base32 characters, no padding
CODE_LENGTH = 8
CODE_TTL_SECONDS = 300.0
MAX_WRONG_ATTEMPTS = 5
TOKEN_ENTROPY_BYTES = 32
TOKEN_PREFIX = "lks_"  # noqa: S105 -- a public marker in front of the secret, not a secret
TOUCH_INTERVAL_SECONDS = 60.0
MAX_NAME_CHARS = 80

DeviceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_CHARS)]
# "paired" is the only success. "none" and "expired" mean there was no live code; "dead" is a code out of attempts.
PairingVerdict = Literal["paired", "wrong", "none", "expired", "dead"]


class Device(BaseModel):
    """A paired device as the owner sees it: never its token or the token's hash."""

    model_config = ConfigDict(frozen=True)
    device_id: str
    name: str
    created_at: float
    last_seen_at: float | None


class StoredDevice(BaseModel):
    """A device with the hash of its token: what the store keeps and the auth check compares against."""

    model_config = ConfigDict(frozen=True)
    device: Device
    token_hash: str


class NewDevice(BaseModel):
    """A device that has just paired, with its token: the only time the token exists in the clear."""

    model_config = ConfigDict(frozen=True)
    device: Device
    token: str


class IssuedCode(BaseModel):
    """A pairing code as shown to the owner, once: the code, who it is for, and when it stops working."""

    model_config = ConfigDict(frozen=True)
    code: str
    device_name: str
    expires_at: float


class PairingCode(BaseModel):
    """The one live pairing code: the hash of the code, the device name the owner chose, when it dies, and misses."""

    model_config = ConfigDict(frozen=True)
    code_hash: str
    device_name: str
    expires_at: float
    wrong_attempts: int


def hash_secret(secret: str) -> str:
    """The SHA-256 hex of a token or a normalized pairing code."""
    return hashlib.sha256(secret.encode()).hexdigest()


def token_from_entropy(entropy: bytes) -> str:
    """A device token from exactly 32 random bytes."""
    if len(entropy) != TOKEN_ENTROPY_BYTES:
        message = f"a device token needs {TOKEN_ENTROPY_BYTES} random bytes, got {len(entropy)}"
        raise ValueError(message)
    return TOKEN_PREFIX + base64.urlsafe_b64encode(entropy).decode().rstrip("=")


def code_from_entropy(entropy: bytes) -> str:
    """A pairing code (8 base32 characters) from exactly 5 random bytes."""
    if len(entropy) != CODE_ENTROPY_BYTES:
        message = f"a pairing code needs {CODE_ENTROPY_BYTES} random bytes, got {len(entropy)}"
        raise ValueError(message)
    return base64.b32encode(entropy).decode()


def display_code(code: str) -> str:
    """The code in two groups of four, as the owner reads it out or types it: `ABCD-EFGH`."""
    half = CODE_LENGTH // 2
    return f"{code[:half]}-{code[half:]}"


def normalize_code(typed: str) -> str:
    """What was typed, without spaces and dashes, upper case: so `abcd efgh` and `ABCD-EFGH` are the same code."""
    return "".join(typed.split()).replace("-", "").upper()


def new_pairing_code(entropy: bytes, device_name: str, now: float) -> tuple[IssuedCode, PairingCode]:
    """A fresh code to show the owner, and the record to store (the code itself is never stored)."""
    code = code_from_entropy(entropy)
    expires_at = now + CODE_TTL_SECONDS
    issued = IssuedCode(code=code, device_name=device_name, expires_at=expires_at)
    return issued, PairingCode(
        code_hash=hash_secret(code), device_name=device_name, expires_at=expires_at, wrong_attempts=0
    )


def judge_pairing(pending: PairingCode | None, typed_code: str, now: float) -> PairingVerdict:
    """Whether a typed code pairs a device, checked against the live code in constant time."""
    if pending is None:
        return "none"
    if now >= pending.expires_at:
        return "expired"
    if pending.wrong_attempts >= MAX_WRONG_ATTEMPTS:
        return "dead"
    if hmac.compare_digest(pending.code_hash, hash_secret(normalize_code(typed_code))):
        return "paired"
    return "wrong"


def after_wrong_attempt(pending: PairingCode) -> PairingCode | None:
    """The code with one more miss, or None when that was its last attempt and it dies."""
    missed = pending.model_copy(update={"wrong_attempts": pending.wrong_attempts + 1})
    return None if missed.wrong_attempts >= MAX_WRONG_ATTEMPTS else missed


def match_token(devices: Sequence[StoredDevice], presented_token: str) -> StoredDevice | None:
    """The device whose token this is, comparing against every device in constant time (no early exit)."""
    presented = hash_secret(presented_token)
    found: StoredDevice | None = None
    for stored in devices:
        if hmac.compare_digest(stored.token_hash, presented):
            found = stored
    return found


def needs_touch(last_seen_at: float | None, now: float) -> bool:
    """Whether `last_seen_at` is old enough to write again: a busy stream must not write on every request."""
    return last_seen_at is None or now - last_seen_at >= TOUCH_INTERVAL_SECONDS
