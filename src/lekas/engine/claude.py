"""Run a prompt on Claude Code through the Agent SDK and stream LEKAS run events.

The SDK bundles a pinned Claude Code CLI, so upgrading the `claude-agent-sdk` package is the only way the CLI changes;
such an upgrade is its own PR. Runs bill the owner's Claude plan: an inherited ANTHROPIC_API_KEY is blanked so the
CLI never switches to per-token billing, and `setting_sources=[]` keeps the owner's own ~/.claude settings, hooks and
CLAUDE.md files out of LEKAS's runs. Tool search is off: with it the CLI shows LEKAS's MCP tools by name only, and the
model guessed their arguments wrong on the first call of every live run (one lost turn each); the dozen schemas cost
little next to that.
"""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, McpServerConfig, query

from lekas.core.instructions import INSTRUCTIONS
from lekas.core.runs import THINKING_STATUS, RunEvent, StatusEvent
from lekas.core.status import StatusTracker
from lekas.engine.translate import run_events_of

BUILT_IN_TOOLS = ("Bash", "Read", "Edit", "Write", "Grep", "Glob", "WebSearch", "WebFetch", "Task", "TodoWrite")


def engine_options(
    workdir: Path,
    model: str,
    servers: dict[str, McpServerConfig],
    extra_tools: list[str],
) -> ClaudeAgentOptions:
    """Options for one LEKAS run: built-in tools plus LEKAS's own MCP tools, all allowed (only payments ask)."""
    return ClaudeAgentOptions(
        model=model,
        system_prompt=INSTRUCTIONS,
        cwd=workdir,
        setting_sources=[],
        include_partial_messages=True,
        mcp_servers=servers,
        allowed_tools=[*BUILT_IN_TOOLS, *extra_tools],
        permission_mode="bypassPermissions",
        env={"ANTHROPIC_API_KEY": "", "ENABLE_TOOL_SEARCH": "false"},  # see the module docstring
    )


async def run_prompt(prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[RunEvent]:
    """Run one prompt to its end, yielding the status line, answer pieces, tool calls and the final result."""
    yield StatusEvent(kind="status", text=THINKING_STATUS)
    status = StatusTracker()
    async for message in query(prompt=prompt, options=options):
        for event in run_events_of(message, status):
            yield event
