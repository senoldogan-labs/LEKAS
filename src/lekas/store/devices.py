"""Paired devices and the one live pairing code, in the LEKAS database file.

Several processes use the file (the daemon answers pairing attempts; `lekasd pair` writes the code), so every attempt
runs in a `BEGIN IMMEDIATE` transaction: a burst of guesses cannot read the same miss count and each count once.
"""

import secrets
import uuid
from pathlib import Path
from types import TracebackType
from typing import Self

import aiosqlite
import structlog
from pydantic import TypeAdapter

from lekas.core.devices import (
    CODE_ENTROPY_BYTES,
    TOKEN_ENTROPY_BYTES,
    Device,
    IssuedCode,
    NewDevice,
    PairingCode,
    PairingVerdict,
    StoredDevice,
    after_wrong_attempt,
    hash_secret,
    judge_pairing,
    match_token,
    needs_touch,
    new_pairing_code,
    token_from_entropy,
)

log = structlog.stdlib.get_logger()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    last_seen_at REAL
);
CREATE TABLE IF NOT EXISTS pairing_code (
    slot INTEGER PRIMARY KEY CHECK (slot = 1),
    code_hash TEXT NOT NULL,
    device_name TEXT NOT NULL,
    expires_at REAL NOT NULL,
    wrong_attempts INTEGER NOT NULL
);
"""

_DEVICE_COLUMNS = "device_id, name, token_hash, created_at, last_seen_at"
_DEVICE_ROW = TypeAdapter(tuple[str, str, str, float, float | None])
_CODE_ROW = TypeAdapter(tuple[str, str, float, int])


class PairingRefused(Exception):
    """A pairing attempt did not pair a device. The verdict says why; the code that was typed is never in the text."""

    def __init__(self, verdict: PairingVerdict) -> None:
        super().__init__(f"pairing refused: {verdict}")
        self.verdict = verdict


class DeviceStore:
    """The devices table and the single pairing-code row of the LEKAS database."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._db: aiosqlite.Connection | None = None

    async def __aenter__(self) -> Self:
        self._db = await aiosqlite.connect(self._path, timeout=10)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(_SCHEMA)
        await self._db.commit()
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._open().close()

    def _open(self) -> aiosqlite.Connection:
        if self._db is None:
            message = f"DeviceStore({self._path}) is used outside `async with`"
            raise RuntimeError(message)
        return self._db

    async def issue_code(self, device_name: str, now: float) -> IssuedCode:
        """Make a pairing code for a device, replacing any earlier one: only one code is ever live."""
        issued, record = new_pairing_code(secrets.token_bytes(CODE_ENTROPY_BYTES), device_name, now)
        db = self._open()
        await db.execute(
            "INSERT OR REPLACE INTO pairing_code VALUES (1, ?, ?, ?, ?)",
            (record.code_hash, record.device_name, record.expires_at, record.wrong_attempts),
        )
        await db.commit()
        log.info("pairing_code_issued", device_name=device_name, expires_at=issued.expires_at)
        return issued

    async def pair(self, typed_code: str, now: float) -> NewDevice:
        """Pair a device with the typed code and return its token (shown once). Raises PairingRefused otherwise.

        A wrong attempt is recorded before the refusal is raised; the fifth wrong attempt deletes the code.
        """
        db = self._open()
        await db.execute("BEGIN IMMEDIATE")
        try:
            pending = await self._pending()
            verdict = judge_pairing(pending, typed_code, now)
            paired = await self._apply(verdict, pending, now)
            await db.commit()
        except Exception:
            await db.rollback()
            raise
        if paired is None:
            log.warning("pairing_refused", verdict=verdict)
            raise PairingRefused(verdict)
        log.info("device_paired", device_id=paired.device.device_id, name=paired.device.name)
        return paired

    async def _pending(self) -> PairingCode | None:
        query = "SELECT code_hash, device_name, expires_at, wrong_attempts FROM pairing_code WHERE slot = 1"
        async with self._open().execute(query) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        code_hash, device_name, expires_at, wrong_attempts = _CODE_ROW.validate_python(tuple(row))
        return PairingCode(
            code_hash=code_hash, device_name=device_name, expires_at=expires_at, wrong_attempts=wrong_attempts
        )

    async def _apply(self, verdict: PairingVerdict, pending: PairingCode | None, now: float) -> NewDevice | None:
        """Write what the verdict means for the code and the devices; the new device when this paired one."""
        db = self._open()
        if pending is None:
            return None
        if verdict == "wrong":
            missed = after_wrong_attempt(pending)
            if missed is None:
                await db.execute("DELETE FROM pairing_code")
            else:
                await db.execute("UPDATE pairing_code SET wrong_attempts = ?", (missed.wrong_attempts,))
            return None
        await db.execute("DELETE FROM pairing_code")  # used, expired or out of attempts: the code is gone either way
        if verdict != "paired":
            return None
        token = token_from_entropy(secrets.token_bytes(TOKEN_ENTROPY_BYTES))
        device = Device(device_id=uuid.uuid4().hex, name=pending.device_name, created_at=now, last_seen_at=None)
        await db.execute(
            "INSERT INTO devices VALUES (?, ?, ?, ?, NULL)",
            (device.device_id, device.name, hash_secret(token), device.created_at),
        )
        return NewDevice(device=device, token=token)

    async def authenticate(self, token: str, now: float) -> Device | None:
        """The device this token belongs to, or None. Notes the time it was seen, at most once a minute."""
        async with self._open().execute(f"SELECT {_DEVICE_COLUMNS} FROM devices") as cursor:  # noqa: S608 -- constant
            rows = await cursor.fetchall()
        found = match_token([_stored(row) for row in rows], token)
        if found is None:
            return None
        if not needs_touch(found.device.last_seen_at, now):
            return found.device
        db = self._open()
        await db.execute("UPDATE devices SET last_seen_at = ? WHERE device_id = ?", (now, found.device.device_id))
        await db.commit()
        return found.device.model_copy(update={"last_seen_at": now})

    async def devices(self) -> list[Device]:
        """Every paired device, oldest first. Tokens and their hashes stay in the store."""
        query = f"SELECT {_DEVICE_COLUMNS} FROM devices ORDER BY created_at, device_id"  # noqa: S608 -- constant
        async with self._open().execute(query) as cursor:
            rows = await cursor.fetchall()
        return [_stored(row).device for row in rows]

    async def revoke(self, device_id: str) -> bool:
        """Delete a device, so its token stops working at once; False when there is no such device."""
        db = self._open()
        cursor = await db.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))
        await db.commit()
        revoked = cursor.rowcount > 0
        if revoked:
            log.info("device_revoked", device_id=device_id)
        return revoked


def _stored(row: aiosqlite.Row) -> StoredDevice:
    device_id, name, token_hash, created_at, last_seen_at = _DEVICE_ROW.validate_python(tuple(row))
    device = Device(device_id=device_id, name=name, created_at=created_at, last_seen_at=last_seen_at)
    return StoredDevice(device=device, token_hash=token_hash)
