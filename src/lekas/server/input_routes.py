"""The owner's input on a held run's page: taps, scrolls, keys and text from the phone."""

import structlog
from fastapi import APIRouter, HTTPException

from lekas.browser.owner_input import InputRejectedError, dispatch, viewport
from lekas.browser.registry import RunBrowsers
from lekas.core.input import InputAccepted, InputBatch
from lekas.server.routes import Live

log = structlog.stdlib.get_logger()


def input_router(live: Live, browsers: RunBrowsers) -> APIRouter:
    """The /runs/{id}/input endpoint over the daemon's store and the browsers of the running runs."""
    router = APIRouter()

    @router.post(
        "/runs/{run_id}/input",
        operation_id="sendInput",
        description=(
            "The owner's taps, scrolls and keys on the held run's page: 1 to 64 events, dispatched in order. x and y "
            "are fractions of the picture, turned into CSS pixels with the page's viewport. 409 when the run is not "
            "held or has no tab. Nothing typed is logged or stored."
        ),
    )
    async def send_input(run_id: str, batch: InputBatch) -> InputAccepted:  # pyright: ignore[reportUnusedFunction] -- registered
        summary = await live.open_store().summary(run_id)
        if summary is None:
            raise HTTPException(404, f"no run {run_id}")
        browser = browsers.get(run_id)
        if summary.state != "running" or browser is None or not browser.gate.held:
            raise HTTPException(409, f"run {run_id} is not held by the owner")
        page = browser.current_page()
        if page is None:
            raise HTTPException(409, f"run {run_id} has no tab to use")
        width, height = await viewport(page)
        try:
            await dispatch(page, batch.events, (width, height))
        except InputRejectedError as error:
            raise HTTPException(422, str(error)) from error
        log.info("owner_input", run_id=run_id, events=len(batch.events))  # counts only: nothing typed is logged
        return InputAccepted(accepted=len(batch.events), url=page.url, width=width, height=height)

    return router
