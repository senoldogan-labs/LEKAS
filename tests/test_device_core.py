"""The pure rules of device tokens and pairing codes."""

import re

import pytest

from lekas.core.devices import (
    CODE_LENGTH,
    CODE_TTL_SECONDS,
    MAX_WRONG_ATTEMPTS,
    TOKEN_PREFIX,
    Device,
    PairingCode,
    StoredDevice,
    after_wrong_attempt,
    code_from_entropy,
    display_code,
    hash_secret,
    judge_pairing,
    match_token,
    needs_touch,
    new_pairing_code,
    normalize_code,
    token_from_entropy,
)


def stored(device_id: str, token: str) -> StoredDevice:
    device = Device(device_id=device_id, name=device_id, created_at=1.0, last_seen_at=None)
    return StoredDevice(device=device, token_hash=hash_secret(token))


def test_a_code_is_eight_base32_characters_and_typing_it_loosely_still_matches() -> None:
    code = code_from_entropy(bytes([0, 1, 2, 3, 4]))
    assert re.fullmatch(r"[A-Z2-7]{8}", code)
    assert len(code) == CODE_LENGTH
    assert display_code(code) == f"{code[:4]}-{code[4:]}"
    assert normalize_code(f" {code[:4].lower()} - {code[4:].lower()}\n") == code
    with pytest.raises(ValueError, match="needs 5 random bytes, got 4"):
        code_from_entropy(bytes(4))


def test_a_token_carries_256_bits_and_is_never_the_hash_that_is_stored() -> None:
    token = token_from_entropy(bytes(range(32)))
    assert token.startswith(TOKEN_PREFIX)
    assert len(token) == len(TOKEN_PREFIX) + 43  # 32 bytes in unpadded base64url
    assert hash_secret(token) != token
    assert token_from_entropy(bytes(32)) != token
    with pytest.raises(ValueError, match="needs 32 random bytes, got 31"):
        token_from_entropy(bytes(31))


def test_the_right_token_finds_its_device_among_several_and_a_near_miss_finds_none() -> None:
    first, second = token_from_entropy(bytes(32)), token_from_entropy(bytes([1] * 32))
    devices = [stored("phone", first), stored("mac", second)]
    found = match_token(devices, second)
    assert found is not None
    assert found.device.device_id == "mac"
    assert match_token(devices, second + "x") is None
    assert match_token(devices, "") is None
    assert match_token([], first) is None


def test_a_pairing_code_lives_five_minutes_and_is_stored_only_as_a_hash() -> None:
    issued, record = new_pairing_code(bytes([9, 8, 7, 6, 5]), "iPhone", 1000.0)
    assert issued.expires_at == record.expires_at == 1000.0 + CODE_TTL_SECONDS == 1300.0
    assert issued.code not in record.model_dump_json()
    assert judge_pairing(record, display_code(issued.code).lower(), 1299.9) == "paired"
    assert judge_pairing(record, issued.code, 1300.0) == "expired"


def test_the_verdict_for_every_state_of_the_code() -> None:
    issued, record = new_pairing_code(bytes([1, 2, 3, 4, 5]), "iPhone", 0.0)
    spent = record.model_copy(update={"wrong_attempts": MAX_WRONG_ATTEMPTS})
    assert judge_pairing(None, issued.code, 1.0) == "none"
    assert judge_pairing(record, "AAAAAAAA", 1.0) == "wrong"
    assert judge_pairing(record, "", 1.0) == "wrong"
    assert judge_pairing(spent, issued.code, 1.0) == "dead"  # even the right code, once the attempts are used up


def test_the_fifth_wrong_attempt_kills_the_code() -> None:
    _, record = new_pairing_code(bytes(5), "iPhone", 0.0)
    live: PairingCode | None = record
    misses = 0
    while live is not None:
        live = after_wrong_attempt(live)
        misses += 1
    assert misses == MAX_WRONG_ATTEMPTS == 5


def test_last_seen_is_rewritten_at_most_once_a_minute() -> None:
    assert needs_touch(None, 100.0)
    assert not needs_touch(100.0, 159.9)
    assert needs_touch(100.0, 160.0)
