"""Pairing and tokens over a real SQLite file: single use, five misses, expiry, concurrency, nothing secret on disk."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from lekas.core.devices import CODE_TTL_SECONDS, MAX_WRONG_ATTEMPTS, display_code
from lekas.store.devices import DeviceStore, PairingRefused


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[DeviceStore]:
    async with DeviceStore(tmp_path / "lekas.sqlite3") as opened:
        yield opened


async def refusal(store: DeviceStore, code: str, now: float) -> str:
    with pytest.raises(PairingRefused) as caught:
        await store.pair(code, now)
    return caught.value.verdict


@pytest.mark.anyio
async def test_pairing_with_the_code_gives_a_token_that_works_until_it_is_revoked(store: DeviceStore) -> None:
    issued = await store.issue_code("iPhone", 100.0)
    paired = await store.pair(display_code(issued.code).lower(), 110.0)
    assert (paired.device.name, paired.device.created_at, paired.device.last_seen_at) == ("iPhone", 110.0, None)

    seen = await store.authenticate(paired.token, 200.0)
    assert seen is not None
    assert (seen.device_id, seen.last_seen_at) == (paired.device.device_id, 200.0)
    assert await store.authenticate(paired.token + "x", 200.0) is None
    assert await store.authenticate("", 200.0) is None

    assert await store.revoke(paired.device.device_id)
    assert not await store.revoke(paired.device.device_id)
    assert await store.authenticate(paired.token, 201.0) is None
    assert await store.devices() == []


@pytest.mark.anyio
async def test_a_code_pairs_once(store: DeviceStore) -> None:
    issued = await store.issue_code("iPhone", 0.0)
    await store.pair(issued.code, 1.0)
    assert await refusal(store, issued.code, 2.0) == "none"
    assert len(await store.devices()) == 1


@pytest.mark.anyio
async def test_a_code_dies_after_five_wrong_attempts_even_for_the_right_code(store: DeviceStore) -> None:
    issued = await store.issue_code("iPhone", 0.0)
    for _ in range(MAX_WRONG_ATTEMPTS):
        assert await refusal(store, "AAAAAAAA", 1.0) == "wrong"
    assert await refusal(store, issued.code, 2.0) == "none"
    assert await store.devices() == []


@pytest.mark.anyio
async def test_four_wrong_attempts_leave_the_code_alive(store: DeviceStore) -> None:
    issued = await store.issue_code("iPhone", 0.0)
    for _ in range(MAX_WRONG_ATTEMPTS - 1):
        assert await refusal(store, "AAAAAAAA", 1.0) == "wrong"
    assert (await store.pair(issued.code, 2.0)).device.name == "iPhone"


@pytest.mark.anyio
async def test_a_code_expires_and_a_new_code_replaces_the_old_one(store: DeviceStore) -> None:
    old = await store.issue_code("iPhone", 0.0)
    assert await refusal(store, old.code, CODE_TTL_SECONDS) == "expired"
    assert await refusal(store, old.code, 1.0) == "none"  # the expired code was deleted

    first = await store.issue_code("iPad", 10.0)
    second = await store.issue_code("iPhone", 11.0)
    assert await refusal(store, first.code, 12.0) == "wrong"
    assert (await store.pair(second.code, 13.0)).device.name == "iPhone"


@pytest.mark.anyio
async def test_a_burst_of_parallel_guesses_gets_five_attempts_in_total(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    async with DeviceStore(path) as owner:
        issued = await owner.issue_code("iPhone", 0.0)

    async def guess() -> str:
        async with DeviceStore(path) as own_connection:
            return await refusal(own_connection, "AAAAAAAA", 1.0)

    verdicts = await asyncio.gather(*(guess() for _ in range(20)))
    assert sorted(verdicts) == ["none"] * 15 + ["wrong"] * 5
    async with DeviceStore(path) as owner:
        assert await refusal(owner, issued.code, 2.0) == "none"


@pytest.mark.anyio
async def test_last_seen_is_written_once_a_minute_and_neither_secret_reaches_the_disk(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    async with DeviceStore(path) as store:
        issued = await store.issue_code("iPhone", 0.0)
        paired = await store.pair(issued.code, 1.0)
        await store.authenticate(paired.token, 100.0)
        await store.authenticate(paired.token, 130.0)  # inside the minute: not written
        [listed] = await store.devices()
    assert listed.last_seen_at == 100.0
    on_disk = b"".join(file.read_bytes() for file in tmp_path.glob("lekas.sqlite3*"))
    assert paired.token.encode() not in on_disk
    assert issued.code.encode() not in on_disk
    assert "hash" not in listed.model_dump_json()  # what the owner is shown has no token material
    async with DeviceStore(path) as reopened:  # the device survives a restart
        assert await reopened.authenticate(paired.token, 500.0) is not None


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
