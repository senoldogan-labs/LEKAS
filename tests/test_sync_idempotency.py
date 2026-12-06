"""A retried send never starts a second run: Idempotency-Key over the real API and the SQLite store."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from pydantic import TypeAdapter

from lekas.core.models import Health
from lekas.core.runs import FinishedEvent, RunEvent, RunSummary
from lekas.server.app import create_app
from lekas.server.routes import RunStarted
from lekas.store.runs import KEY_LIFETIME_SECONDS, RunStore

pytestmark = pytest.mark.anyio
_SUMMARIES = TypeAdapter(list[RunSummary])
BASE = "http://lekas.test"


async def quick(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield FinishedEvent(kind="finished", ok=True, answer=prompt, turns=1, duration_ms=1, cost_usd=None, session_id="s")


async def test_duplicates_sent_at_once_start_one_run_and_the_rest_get_200(tmp_path: Path) -> None:
    app = create_app(tmp_path, quick)
    key = {"Idempotency-Key": str(uuid.uuid4())}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=BASE) as client,
    ):
        sent = await asyncio.gather(*(client.post("/runs", json={"prompt": "selam"}, headers=key) for _ in range(6)))
        other_key = await client.post("/runs", json={"prompt": "selam"}, headers={"Idempotency-Key": str(uuid.uuid4())})
        no_key = [await client.post("/runs", json={"prompt": "selam"}) for _ in range(2)]
        runs = _SUMMARIES.validate_json((await client.get("/runs")).text)
        for run in runs:
            await client.get(f"/runs/{run.run_id}/events")  # returns when the run has ended, before the store closes
        bad = await client.post("/runs", json={"prompt": "x"}, headers={"Idempotency-Key": "not-a-uuid"})
    ids = {RunStarted.model_validate_json(r.text).run_id for r in sent}
    assert sorted(r.status_code for r in sent) == [200] * 5 + [201]
    assert len(ids) == 1
    assert (other_key.status_code, [r.status_code for r in no_key], bad.status_code) == (201, [201, 201], 422)
    assert len(runs) == 4  # the one keyed run, the other key's run, and two unkeyed runs
    assert ids <= {r.run_id for r in runs}


async def test_a_key_names_its_run_for_24_hours_and_survives_a_restart(tmp_path: Path) -> None:
    path, now, key = tmp_path / "lekas.sqlite3", time.time(), str(uuid.uuid4())
    async with RunStore(path) as store:
        first = await store.create_once(key, "run-a", "selam", now)
        again = await store.create_once(key, "run-b", "selam", now + KEY_LIFETIME_SECONDS - 1)
    async with RunStore(path) as store:  # the daemon restarted
        after_restart = await store.create_once(key, "run-c", "selam", now + KEY_LIFETIME_SECONDS - 1)
        expired = await store.create_once(key, "run-d", "selam", now + KEY_LIFETIME_SECONDS + 1)
        recorded = [r.run_id for r in await store.recent(10)]
    assert (first, again, after_restart, expired) == ("run-a", "run-a", "run-a", "run-d")
    assert sorted(recorded) == ["run-a", "run-d"]


async def test_opening_the_store_prunes_expired_keys(tmp_path: Path) -> None:
    path, key = tmp_path / "lekas.sqlite3", str(uuid.uuid4())
    async with RunStore(path) as store:
        await store.create_once(key, "old", "selam", time.time() - 2 * KEY_LIFETIME_SECONDS)
    async with RunStore(path) as store:
        replacement = await store.create_once(key, "new", "selam", time.time() - 2 * KEY_LIFETIME_SECONDS)
    assert replacement == "new"


async def test_health_reports_the_api_version(tmp_path: Path) -> None:
    app = create_app(tmp_path, quick)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=BASE) as client,
    ):
        health = Health.model_validate_json((await client.get("/health")).text)
    assert health.api_version == 1


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
