"""The owner steers a run while it works: the engine hands messages to the agent without restarting it.

The SDK boundary is scripted (`FakeSdk` reads the prompt stream the way `Query.stream_input` does and answers with what
Claude Code sends); everything on our side of it is real. One opt-in live test steers a real run.
"""

import asyncio
import contextlib
import os
from collections.abc import AsyncIterable, AsyncIterator, Callable
from pathlib import Path

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from pydantic import BaseModel

from lekas.core.runs import FinishedEvent, RunEvent, SteeredEvent, ToolDoneEvent, ToolEvent
from lekas.engine.claude import engine_options, run_prompt
from lekas.engine.inbox import Inbox, InboxClosed


class Written(BaseModel):
    """One user message the engine wrote to Claude Code's stdin."""

    uuid: str
    message: dict[str, str]


class FakeSdk:
    """Claude Code behind the SDK: collects what the engine writes and plays a script of what it sends back."""

    def __init__(self, script: Callable[["FakeSdk"], AsyncIterator[Message]]) -> None:
        self.written: list[Written] = []
        self._script = script
        self._changed = asyncio.Event()

    def __call__(
        self, *, prompt: AsyncIterable[dict[str, object]], options: ClaudeAgentOptions
    ) -> AsyncIterator[Message]:
        return self._play(prompt)

    async def _play(self, prompt: AsyncIterable[dict[str, object]]) -> AsyncIterator[Message]:
        async def write_as_yielded() -> None:
            async for message in prompt:
                self.written.append(Written.model_validate(message))
                self._changed.set()

        writer = asyncio.create_task(write_as_yielded())
        try:
            async for message in self._script(self):
                yield message
        finally:
            writer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await writer

    async def written_count(self, count: int) -> None:
        while len(self.written) < count:
            self._changed.clear()
            await self._changed.wait()

    @property
    def ids(self) -> list[str]:
        return [w.uuid for w in self.written]

    def echo(self, index: int) -> UserMessage:
        """What Claude Code sends back once it has taken the index-th written message into its turn."""
        return UserMessage(content=self.written[index].message["content"], uuid=self.written[index].uuid)


def tool_call() -> AssistantMessage:
    return AssistantMessage(content=[ToolUseBlock(id="t1", name="Bash", input={"command": "ls"})], model="m")


def tool_result() -> UserMessage:
    return UserMessage(content=[ToolResultBlock(tool_use_id="t1", content="ok", is_error=False)])


def result(taken: list[str], *, is_error: bool = False) -> ResultMessage:
    done = {"subtype": "success", "duration_ms": 10, "duration_api_ms": 5, "num_turns": 2, "session_id": "s"}
    return ResultMessage(**done, is_error=is_error, result="Bitti.", user_message_uuids=taken)  # pyright: ignore[reportArgumentType]


async def run_steered(
    script: Callable[[FakeSdk], AsyncIterator[Message]], *typed: str
) -> tuple[FakeSdk, Inbox, list[RunEvent]]:
    """Run a prompt against the scripted agent; the owner types `typed` as soon as the first tool call shows."""
    sdk, inbox, events = FakeSdk(script), Inbox(), list[RunEvent]()
    async for event in run_prompt("başla", engine_options(Path("."), "m", {}, []), inbox, sdk):
        events.append(event)
        if isinstance(event, ToolEvent):
            for text in typed:
                inbox.put(text)
    return sdk, inbox, events


@pytest.mark.anyio
async def test_messages_typed_mid_run_reach_the_agent_in_order_without_restarting_it() -> None:
    async def script(sdk: FakeSdk) -> AsyncIterator[Message]:
        yield tool_call()
        await sdk.written_count(3)  # the prompt and both messages went to the agent while its tool call ran
        yield sdk.echo(1)
        yield sdk.echo(2)
        yield tool_result()
        yield result(sdk.ids)

    sdk, inbox, events = await run_steered(script, "bir", "iki")

    assert [e.text for e in events if isinstance(e, SteeredEvent)] == ["bir", "iki"]
    assert [type(e) for e in events[-4:]] == [SteeredEvent, SteeredEvent, ToolDoneEvent, FinishedEvent]
    assert [w.message["content"] for w in sdk.written] == ["başla", "bir", "iki"]  # one run took all three
    assert inbox.leftover() == []


@pytest.mark.anyio
async def test_a_message_that_comes_too_late_for_the_turn_gets_a_turn_of_its_own() -> None:
    async def script(sdk: FakeSdk) -> AsyncIterator[Message]:
        yield tool_call()
        await sdk.written_count(2)
        yield tool_result()
        yield result(sdk.ids[:1])  # this turn ended before it took the second message in
        yield sdk.echo(1)
        yield result(sdk.ids[1:])

    _, _, events = await run_steered(script, "geç kaldı")

    assert [type(e) for e in events[-3:]] == [ToolDoneEvent, SteeredEvent, FinishedEvent]


@pytest.mark.anyio
async def test_a_run_that_ends_keeps_what_the_agent_never_took_in() -> None:
    async def script(sdk: FakeSdk) -> AsyncIterator[Message]:
        yield tool_call()
        await sdk.written_count(2)
        yield result([], is_error=True)

    _, inbox, events = await run_steered(script, "yazıldı ama alınmadı")

    assert isinstance(events[-1], FinishedEvent)
    assert inbox.leftover() == ["yazıldı ama alınmadı"]
    with pytest.raises(InboxClosed):
        inbox.put("çok geç")


@pytest.mark.live
@pytest.mark.anyio
async def test_a_live_run_takes_a_message_typed_while_it_works(tmp_path: Path) -> None:
    if os.environ.get("LEKAS_LIVE") != "1":
        pytest.skip("live runs use the owner's Claude plan: set LEKAS_LIVE=1 to run")
    inbox, events = Inbox(), list[RunEvent]()
    prompt = "Run `sleep 15` with the Bash tool once, then reply with the word TAMAM."
    async for event in run_prompt(prompt, engine_options(tmp_path, "sonnet", {}, []), inbox):
        events.append(event)
        if isinstance(event, ToolEvent):
            inbox.put("Cevabın sonuna MAVİ kelimesini de ekle.")
    finished = events[-1]
    assert isinstance(finished, FinishedEvent)
    assert finished.ok
    assert sum(isinstance(e, SteeredEvent) for e in events) == 1
    assert sum(isinstance(e, ToolEvent) for e in events) == 1  # steering did not repeat the tool call
    assert "MAVİ" in finished.answer


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
