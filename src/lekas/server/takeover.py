"""The owner takes a run's browser over from the phone and hands it back."""

import contextlib

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import RunBrowser
from lekas.core.runs import held_events, released_events
from lekas.server.hub import NotRunning, RunHub
from lekas.server.routes import Live


class TakenOver(BaseModel):
    """The run's browser is the owner's; `url` is the page the run was on (None: it has no tab)."""

    held: bool
    url: str | None


class HandedBack(BaseModel):
    """The run's browser is the run's again."""

    held: bool


async def release_hold(hub: RunHub, browsers: RunBrowsers, run_id: str) -> bool:
    """Hand a run's browser back if the owner holds it: record `released`, then let the run's tools go on.

    A run that ended meanwhile has no event to record; its hold is dropped all the same. Returns whether it was held.
    """
    browser = browsers.get(run_id)
    if browser is None or not browser.gate.held:
        return False
    with contextlib.suppress(NotRunning):
        for event in released_events():
            await hub.record(run_id, event)
    return browser.release()


async def release_before_stop(hub: RunHub, browsers: RunBrowsers, run_id: str) -> None:
    """The hub's stop hook: a held run is handed back first, so its record shows `released` before it ends."""
    await release_hold(hub, browsers, run_id)


async def _record_held(hub: RunHub, run_id: str, browser: RunBrowser) -> None:
    try:
        for event in held_events():
            await hub.record(run_id, event)
    except NotRunning as error:
        browser.release()
        raise HTTPException(409, str(error)) from error


def takeover_router(live: Live, browsers: RunBrowsers) -> APIRouter:
    """The /runs/{id}/takeover and /runs/{id}/handback endpoints."""
    router = APIRouter()

    @router.post(
        "/runs/{run_id}/takeover",
        operation_id="takeOverRun",
        description=(
            "The run's browser tools wait before their next action until handback; an action already running "
            "finishes first, then this answers. Idempotent. 409 when the run is not running."
        ),
    )
    async def take_over(run_id: str) -> TakenOver:  # pyright: ignore[reportUnusedFunction] -- registered
        summary = await live.open_store().summary(run_id)
        if summary is None:
            raise HTTPException(404, f"no run {run_id}")
        if summary.state != "running":
            raise HTTPException(409, f"run {run_id} is not running")
        browser = browsers.get(run_id)
        if browser is None:
            raise HTTPException(409, f"run {run_id} has no browser to take over")
        if browser.hold():
            await _record_held(live.running_hub(), run_id, browser)
        await browser.gate.idle()
        return TakenOver(held=True, url=browser.current_url())

    @router.post(
        "/runs/{run_id}/handback",
        operation_id="handBackRun",
        description=(
            "The run's browser is the run's again. The next browser tool result the model gets starts with a note "
            "that the owner used the page and where it is now. Idempotent."
        ),
    )
    async def hand_back(run_id: str) -> HandedBack:  # pyright: ignore[reportUnusedFunction] -- registered
        if await live.open_store().summary(run_id) is None:
            raise HTTPException(404, f"no run {run_id}")
        await release_hold(live.running_hub(), browsers, run_id)
        return HandedBack(held=False)

    return router
