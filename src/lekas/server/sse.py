"""Server-Sent Events framing of run events (parsed on the apps by LekasKit's ServerSentEventParser)."""

from pydantic import TypeAdapter

from lekas.core.runs import NumberedEvent, RunEvent

_EVENT = TypeAdapter[RunEvent](RunEvent)


def sse_frame(numbered: NumberedEvent) -> str:
    """One SSE frame: the place in the run as `id`, the event kind as `event`, the event as JSON `data`."""
    data = _EVENT.dump_json(numbered.event).decode()
    return f"id: {numbered.seq}\nevent: {numbered.event.kind}\ndata: {data}\n\n"
