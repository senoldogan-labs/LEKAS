"""The run endpoints: start a run, list runs, read one, stop one, and follow its events as Server-Sent Events."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import UUID4, BaseModel, Field

from lekas.core.attachments import MAX_ATTACHMENTS_PER_RUN, Attachment, prompt_with
from lekas.core.runs import AttachmentsEvent, RunEvent, RunSummary
from lekas.server.changes import follow_changes
from lekas.server.hub import NotRunning, RunHub
from lekas.server.sse import HEARTBEAT_SECONDS, HIGH_WATER_HEADER, SSE_HEADERS, change_frame, sse_frame, with_heartbeat
from lekas.store.attachments import AttachmentStore, UnknownAttachment
from lekas.store.runs import RunStore


class StartRun(BaseModel):
    """What the owner asks for, with the ids of files uploaded to POST /attachments."""

    prompt: str
    attachments: list[str] = Field(default_factory=list, max_length=MAX_ATTACHMENTS_PER_RUN)


class RunStarted(BaseModel):
    """The id of the run that started."""

    run_id: str


class SteerRun(BaseModel):
    """What the owner types into the composer of a running run."""

    text: str = Field(min_length=1, max_length=8000)


class SteerAccepted(BaseModel):
    """The message is queued; the run's `steered` event says when the agent took it in."""

    accepted: bool


@dataclass
class Live:
    """The hub and store the app opens at startup (None until then)."""

    hub: RunHub | None
    store: RunStore | None
    heartbeat_seconds: float = HEARTBEAT_SECONDS

    def running_hub(self) -> RunHub:
        """The hub, or 503 while the daemon starts."""
        if self.hub is None:
            raise HTTPException(503, "the daemon is starting")
        return self.hub

    async def summary_of(self, run_id: str) -> RunSummary:
        """One run's summary, or 404."""
        summary = await self.open_store().summary(run_id)
        if summary is None:
            raise HTTPException(404, f"no run {run_id}")
        return summary

    def open_store(self) -> RunStore:
        """The store, or 503 while the daemon starts."""
        if self.store is None:
            raise HTTPException(503, "the daemon is starting")
        return self.store


def runs_router(live: Live, attachments: AttachmentStore) -> APIRouter:
    """The /runs endpoints over the daemon's live hub and store; runs may name files in `attachments`."""
    router = APIRouter()
    router.include_router(_start_router(live, attachments))
    router.include_router(_changes_router(live))

    @router.get("/runs", operation_id="listRuns")
    async def list_runs(limit: int = 50) -> list[RunSummary]:  # pyright: ignore[reportUnusedFunction] -- registered
        return await live.open_store().recent(limit)

    @router.get("/runs/{run_id}", operation_id="getRun")
    async def get_run(run_id: str) -> RunSummary:
        return await live.summary_of(run_id)

    @router.post("/runs/{run_id}/stop", operation_id="stopRun")
    async def stop_run(run_id: str) -> RunSummary:  # pyright: ignore[reportUnusedFunction] -- registered
        await get_run(run_id)
        try:
            await live.running_hub().stop(run_id)
        except NotRunning as error:
            raise HTTPException(409, str(error)) from error
        return await get_run(run_id)

    @router.get(
        "/runs/{run_id}/events",
        operation_id="followRun",
        response_class=StreamingResponse,
        description=(
            "Server-Sent Events: each event's `id` is its seq. Resume after a break with `?after=<seq>` or the "
            "`Last-Event-ID` header; the header wins when both are given, because a client that reconnects "
            "automatically keeps its first `after` in the URL but updates the header. A `: ping` comment arrives "
            "after every 15 s without an event. The stream can end before the run's `finished` event (the daemon "
            "stopped, or the reader fell behind): reconnect with the last seq. The `X-Lekas-High-Water` response "
            "header is the run's newest seq when the stream opened (-1 when it has no events): the client has caught "
            "up once it holds that seq, and had missed nothing when the header does not exceed its cursor."
        ),
        responses={200: {"headers": {HIGH_WATER_HEADER: {"schema": {"type": "integer"}}}}},
    )
    async def follow_run(  # pyright: ignore[reportUnusedFunction] -- registered
        run_id: str, after: int = -1, last_event_id: Annotated[str | None, Header()] = None
    ) -> StreamingResponse:
        await get_run(run_id)
        high_water = await live.open_store().last_seq(run_id)
        cursor = after if last_event_id is None else _cursor_of(last_event_id)
        events = (sse_frame(numbered) async for numbered in live.running_hub().follow(run_id, cursor))
        frames = with_heartbeat(events, live.heartbeat_seconds)
        headers = {**SSE_HEADERS, HIGH_WATER_HEADER: str(high_water)}
        return StreamingResponse(frames, media_type="text/event-stream", headers=headers)

    return router


def _start_router(live: Live, attachments: AttachmentStore) -> APIRouter:
    """POST /runs: start a run, once per Idempotency-Key."""
    router = APIRouter()

    @router.post(
        "/runs",
        operation_id="startRun",
        status_code=201,
        description=(
            "Starts a run (201). Send an `Idempotency-Key` (a UUID made when the owner presses Send): the same key "
            "within 24 h starts nothing and answers 200 with the first run's id, so a retried send never starts a "
            "second run."
        ),
        responses={
            200: {"description": "The Idempotency-Key already started this run."},
            422: {"description": "An unknown attachment id."},
        },
    )
    async def start_run(  # pyright: ignore[reportUnusedFunction] -- registered
        body: StartRun, response: Response, idempotency_key: Annotated[UUID | None, Header()] = None
    ) -> RunStarted:
        files = _attached(attachments, body.attachments)
        first: list[RunEvent] = [AttachmentsEvent(kind="attachments", files=[a for a, _ in files])] if files else []
        hub, model_prompt = live.running_hub(), prompt_with(body.prompt, files)
        if idempotency_key is None:
            return RunStarted(run_id=await hub.start_with(body.prompt, model_prompt, first))
        started = await hub.start_once(str(idempotency_key), body.prompt, model_prompt, first)
        if not started.created:
            response.status_code = 200
        return RunStarted(run_id=started.run_id)

    return router


def _changes_router(live: Live) -> APIRouter:
    """GET /changes: the run list's change feed."""
    router = APIRouter()

    @router.get(
        "/changes",
        operation_id="followChanges",
        response_class=StreamingResponse,
        description=(
            "Server-Sent Events of the run list: a `run` event carries a `RunSummary`, its `revision` is the `id`. "
            "Sends the summaries changed after `?after=<revision>` (0 is all), each run once with its newest, then "
            "each change as it happens. Resume with the last `id` as `?after=` or `Last-Event-ID` (the header wins). "
            "A `: ping` comment arrives after every 15 s without an event."
        ),
    )
    async def follow_the_changes(  # pyright: ignore[reportUnusedFunction] -- registered
        after: int = 0, last_event_id: Annotated[str | None, Header()] = None
    ) -> StreamingResponse:
        cursor = after if last_event_id is None else _cursor_of(last_event_id)
        changes = follow_changes(live.open_store(), live.running_hub().changes, cursor)
        frames = with_heartbeat((change_frame(summary) async for summary in changes), live.heartbeat_seconds)
        return StreamingResponse(frames, media_type="text/event-stream", headers=SSE_HEADERS)

    return router


def steer_router(live: Live) -> APIRouter:
    """The endpoint that hands the owner's message to a run that is working."""
    router = APIRouter()

    @router.post(
        "/runs/{run_id}/messages",
        operation_id="steerRun",
        status_code=202,
        responses={409: {"description": "The run is not running; the app keeps the text in the composer."}},
    )
    async def steer_run(  # pyright: ignore[reportUnusedFunction] -- registered
        run_id: str, body: SteerRun, idempotency_key: Annotated[UUID4 | None, Header()] = None
    ) -> SteerAccepted:
        await live.summary_of(run_id)
        try:
            live.running_hub().steer(run_id, body.text)
        except NotRunning as error:
            raise HTTPException(409, str(error)) from error
        return SteerAccepted(accepted=True)

    return router


def _attached(store: AttachmentStore, ids: list[str]) -> list[tuple[Attachment, str]]:
    """The files a new run names, with their paths; 422 for an id no upload has."""
    try:
        return store.find(ids)
    except UnknownAttachment as error:
        raise HTTPException(422, str(error)) from error


def _cursor_of(last_event_id: str) -> int:
    try:
        return int(last_event_id)
    except ValueError as error:
        raise HTTPException(400, f"Last-Event-ID must be the integer id of an event, got {last_event_id!r}") from error
