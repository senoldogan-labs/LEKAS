"""The daemon's API answers over real HTTP semantics (ASGI transport, no mocks)."""

from pathlib import Path

import httpx
import pytest

from lekas.browser.registry import RunBrowsers
from lekas.cli import engine_runner, openapi_json
from lekas.core.models import Health
from lekas.engine.inbox import Inboxes
from lekas.server.app import create_app


@pytest.mark.anyio
async def test_health_reports_ok_and_the_version(tmp_path: Path) -> None:
    transport = httpx.ASGITransport(app=create_app(tmp_path, engine_runner(tmp_path, RunBrowsers(), Inboxes())))
    async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    health = Health.model_validate_json(response.text)
    assert health.status == "ok"
    assert health.version


def test_committed_contract_matches_the_code() -> None:
    committed = (Path(__file__).parent.parent / "openapi.json").read_text()
    assert committed == openapi_json(), "openapi.json is stale: run `uv run lekasd openapi > openapi.json`"
    assert '"/runs/{run_id}/events"' in committed


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
