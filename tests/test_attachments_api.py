"""Attachments over the real app: upload a file, start a run that names it, and the model reads its path."""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from lekas.core.attachments import MAX_ATTACHMENT_BYTES, Attachment
from lekas.core.models import Health
from lekas.core.runs import AttachmentsEvent, FinishedEvent, RunEvent, RunSummary
from lekas.server.app import create_app
from lekas.server.routes import RunStarted


async def echoing(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    """A run whose answer is the prompt the model got."""
    yield FinishedEvent(kind="finished", ok=True, answer=prompt, turns=1, duration_ms=5, cost_usd=None, session_id="s")


def upload_headers(name: str, mime: str) -> dict[str, str]:
    return {"X-Lekas-Filename": name, "Content-Type": mime}


@pytest.mark.anyio
async def test_an_uploaded_file_reaches_the_model_by_its_path(tmp_path: Path) -> None:
    app = create_app(tmp_path, echoing)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
            health = Health.model_validate_json((await client.get("/health")).text)
            uploaded = await client.post(
                "/attachments",
                content=b"%PDF-1.7 cv",
                headers=upload_headers("%C3%96zge%C3%A7mi%C5%9F.pdf", "application/pdf"),
            )
            attachment = Attachment.model_validate_json(uploaded.text)
            body = {"prompt": "CV'yi özetle", "attachments": [attachment.id]}
            run = RunStarted.model_validate_json((await client.post("/runs", json=body)).text)
            stream = (await client.get(f"/runs/{run.run_id}/events")).text
            summary = RunSummary.model_validate_json((await client.get(f"/runs/{run.run_id}")).text)
            fetched = await client.get(f"/attachments/{attachment.id}")
            missing = await client.get("/attachments/att_" + "0" * 32)
    path = tmp_path / "attachments" / attachment.id / "Özgeçmiş.pdf"
    assert health.attachments
    assert uploaded.status_code == 201
    assert (attachment.name, attachment.mime, attachment.size) == ("Özgeçmiş.pdf", "application/pdf", 11)
    assert path.read_bytes() == b"%PDF-1.7 cv"
    assert summary.prompt == "CV'yi özetle"
    first = AttachmentsEvent.model_validate_json(stream.splitlines()[2].removeprefix("data: "))
    assert first.files == [attachment]  # history shows the file with the message
    assert (fetched.status_code, fetched.content) == (200, b"%PDF-1.7 cv")
    assert fetched.headers["content-type"] == "application/pdf"
    assert missing.status_code == 404
    answer = FinishedEvent.model_validate_json(stream.rstrip().splitlines()[-1].removeprefix("data: ")).answer
    assert answer.startswith("CV'yi özetle\n\n")
    assert f"- {path.resolve()} (application/pdf, 11 bytes)" in answer


@pytest.mark.anyio
async def test_bad_uploads_and_unknown_ids_are_refused(tmp_path: Path) -> None:
    app = create_app(tmp_path, echoing)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
            hidden = await client.post("/attachments", content=b"x", headers=upload_headers("..%2F.env", "text/plain"))
            nameless = await client.post("/attachments", content=b"x")
            big = await client.post(
                "/attachments", content=b"0" * (MAX_ATTACHMENT_BYTES + 1), headers=upload_headers("a.bin", "x/y")
            )
            outside = await client.post("/runs", json={"prompt": "x", "attachments": ["../lekas.sqlite3"]})
            missing = await client.post("/runs", json={"prompt": "x", "attachments": ["att_" + "0" * 32]})
    assert (hidden.status_code, nameless.status_code, big.status_code) == (400, 422, 413)
    assert (outside.status_code, missing.status_code) == (422, 422)
    assert "unknown attachment att_000" in missing.text
    assert list((tmp_path / "attachments").iterdir()) == []


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
