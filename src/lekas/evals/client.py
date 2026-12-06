"""One scenario run against a daemon: start it, follow its events, and stamp each with the seconds since the start."""

import asyncio
import time

import httpx
from pydantic import BaseModel

from lekas.core.evals import TimedEvent
from lekas.core.runs import FinishedEvent
from lekas.evals.sse import read_events

OK, CREATED, CONFLICT = 200, 201, 409


class DaemonError(RuntimeError):
    """The daemon answered something a run cannot go on from, or could not be reached."""


class _Started(BaseModel):
    run_id: str


def _refusal(response: httpx.Response) -> DaemonError:
    request = response.request
    return DaemonError(f"{request.method} {request.url} answered {response.status_code}: {response.text}")


async def _start(client: httpx.AsyncClient, prompt: str) -> str:
    response = await client.post("/runs", json={"prompt": prompt})
    if response.status_code != CREATED:
        raise _refusal(response)
    return _Started.model_validate_json(response.text).run_id


async def _follow(client: httpx.AsyncClient, run_id: str, started: float, events: list[TimedEvent]) -> None:
    """Append the run's events to `events` until it finishes or the stream ends."""
    async with client.stream("GET", f"/runs/{run_id}/events") as response:
        if response.status_code != OK:
            await response.aread()
            raise _refusal(response)
        async for event in read_events(response.aiter_lines()):
            events.append(TimedEvent(at=time.monotonic() - started, event=event))
            if isinstance(event, FinishedEvent):
                return


async def _stop(client: httpx.AsyncClient, run_id: str) -> None:
    """Stop a run that outlived its time, so it stops using the plan. A run that just ended on its own is fine."""
    response = await client.post(f"/runs/{run_id}/stop")
    if response.status_code not in {OK, CONFLICT}:
        raise _refusal(response)


async def run_prompt(client: httpx.AsyncClient, prompt: str, timeout_s: float) -> list[TimedEvent]:
    """Run `prompt` on the daemon and return its timed events. A run still going after `timeout_s` is stopped and
    returns the events it had (scoring then fails it as never finished)."""
    started = time.monotonic()
    try:
        run_id = await _start(client, prompt)
    except httpx.TransportError as error:
        message = f"daemon not reachable at {client.base_url}: {error!r}"
        raise DaemonError(message) from error
    events: list[TimedEvent] = []
    try:
        async with asyncio.timeout(timeout_s):
            await _follow(client, run_id, started, events)
    except TimeoutError:
        await _stop(client, run_id)
    return events
