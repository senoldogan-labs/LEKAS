"""The run endpoints: start a run, list runs, read one, stop one, and follow its events as Server-Sent Events."""

from dataclasses import dataclass

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from lekas.core.runs import RunSummary
from lekas.server.hub import NotRunning, RunHub
from lekas.server.sse import sse_frame
from lekas.store.runs import RunStore


class StartRun(BaseModel):
    """What the owner asks for."""

    prompt: str


class RunStarted(BaseModel):
    """The id of the run that started."""

    run_id: str


@dataclass
class Live:
    """The hub and store the app opens at startup (None until then)."""

    hub: RunHub | None
    store: RunStore | None

    def running_hub(self) -> RunHub:
        """The hub, or 503 while the daemon starts."""
        if self.hub is None:
            raise HTTPException(503, "the daemon is starting")
        return self.hub

    def open_store(self) -> RunStore:
        """The store, or 503 while the daemon starts."""
        if self.store is None:
            raise HTTPException(503, "the daemon is starting")
        return self.store


def runs_router(live: Live) -> APIRouter:
    """The /runs endpoints over the daemon's live hub and store."""
    router = APIRouter()

    @router.post("/runs", operation_id="startRun", status_code=201)
    async def start_run(body: StartRun) -> RunStarted:  # pyright: ignore[reportUnusedFunction] -- registered
        return RunStarted(run_id=await live.running_hub().start(body.prompt))

    @router.get("/runs", operation_id="listRuns")
    async def list_runs(limit: int = 50) -> list[RunSummary]:  # pyright: ignore[reportUnusedFunction] -- registered
        return await live.open_store().recent(limit)

    @router.get("/runs/{run_id}", operation_id="getRun")
    async def get_run(run_id: str) -> RunSummary:
        summary = await live.open_store().summary(run_id)
        if summary is None:
            raise HTTPException(404, f"no run {run_id}")
        return summary

    @router.post("/runs/{run_id}/stop", operation_id="stopRun")
    async def stop_run(run_id: str) -> RunSummary:  # pyright: ignore[reportUnusedFunction] -- registered
        await get_run(run_id)
        try:
            await live.running_hub().stop(run_id)
        except NotRunning as error:
            raise HTTPException(409, str(error)) from error
        return await get_run(run_id)

    @router.get("/runs/{run_id}/events", operation_id="followRun", response_class=StreamingResponse)
    async def follow_run(run_id: str, after: int = -1) -> StreamingResponse:  # pyright: ignore[reportUnusedFunction] -- registered
        await get_run(run_id)
        frames = (sse_frame(numbered) async for numbered in live.running_hub().follow(run_id, after))
        return StreamingResponse(frames, media_type="text/event-stream")

    return router
