"""Reading the daemon's Server-Sent Events: `data:` lines of a frame are one JSON run event."""

from collections.abc import AsyncIterator

from pydantic import TypeAdapter

from lekas.core.runs import RunEvent

_EVENT = TypeAdapter[RunEvent](RunEvent)


async def read_events(lines: AsyncIterator[str]) -> AsyncIterator[RunEvent]:
    """The run events of an SSE body, one per frame, as its lines arrive."""
    data: list[str] = []
    async for line in lines:
        if line.startswith("data:"):
            data.append(line.removeprefix("data:").removeprefix(" "))
        elif line == "" and data:
            yield _EVENT.validate_json("\n".join(data))
            data = []
    if data:
        yield _EVENT.validate_json("\n".join(data))
