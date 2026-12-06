"""`lekasd eval` end to end against a real daemon app (the real API and store, over a socket) whose engine is scripted.

The engine is replaced by a scripted runner (the boundary fake AGENTS.md allows); no live Claude runs here.
"""

import asyncio
import socket
import sys
import threading
import time
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from pydantic import TypeAdapter

from lekas.cli import main
from lekas.core.evals import ScenarioError, parse_report
from lekas.core.runs import DeltaEvent, FinishedEvent, RunEvent, RunSummary, ToolDoneEvent, ToolEvent
from lekas.evals.command import EvalArguments, load_scenarios, run_eval
from lekas.server.app import create_app
from lekas.server.hub import Runner

_SUMMARIES = TypeAdapter(list[RunSummary])
SCENARIO = 'name = "{}"\nprompt = "{}"\ntags = ["memory"]\n\n[[checks]]\nkind = "{}"\n{} = "{}"\n'


def remembering(recalled: str) -> Runner:
    """A runner whose engine saves a fact when asked to remember and answers `recalled` when asked to recall."""

    async def run(_: str, prompt: str) -> AsyncIterator[RunEvent]:
        saving = prompt.startswith("Remember")
        tool = "mcp__lekas__memory_save" if saving else "mcp__lekas__memory_search"
        answer = "Tamam" if saving else recalled
        yield ToolEvent(kind="tool", tool_id="t1", tool=tool, summary="")
        yield ToolDoneEvent(kind="tool_done", tool_id="t1", ok=True)
        yield DeltaEvent(kind="delta", text=answer)
        yield FinishedEvent(
            kind="finished", ok=True, answer=answer, turns=2, duration_ms=1, cost_usd=0.01, session_id=""
        )

    return run


async def hanging(_: str, prompt: str) -> AsyncIterator[RunEvent]:
    await asyncio.sleep(60)
    yield DeltaEvent(kind="delta", text=prompt)


@contextmanager
def daemon(home: Path, runner: Runner) -> Generator[str]:
    """The daemon's real app on a free local port until the block ends; yields its base URL."""
    home.mkdir(exist_ok=True)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(home, runner), log_level="warning"))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve([sock])))
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join()
        sock.close()


def checkout(root: Path) -> Path:
    """A repo-shaped folder (`evals/` beside `tests/fixtures/browser/`) with a remember and a recall scenario."""
    (root / "tests" / "fixtures" / "browser").mkdir(parents=True)
    scenarios = root / "evals"
    scenarios.mkdir()
    remember = SCENARIO.format("memory-remember", "Remember this", "tool_called", "prefix", "mcp__lekas__memory_save")
    recall = SCENARIO.format("memory-recall", "What is it?", "answer_contains", "text", "turquoise-47")
    (scenarios / "memory_1_remember.toml").write_text(remember)
    (scenarios / "memory_2_recall.toml").write_text(recall)
    return scenarios


def arguments(url: str, scenarios: Path, out: Path | None, baseline: Path | None, timeout: float) -> EvalArguments:
    args = EvalArguments()
    args.daemon, args.scenarios, args.tag, args.repeat = url, scenarios, "memory", 2
    args.out, args.baseline, args.ratio, args.timeout = out, baseline, 1.25, timeout
    return args


def test_the_command_runs_scenarios_prints_the_table_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    scenarios, out = checkout(tmp_path / "repo"), tmp_path / "report.json"
    with daemon(tmp_path / "home", remembering("turquoise-47")) as url:
        argv = ["lekasd", "eval", "--daemon", url, "--scenarios", str(scenarios), "--repeat", "2", "--out", str(out)]
        monkeypatch.setattr(sys, "argv", [*argv, "--tag", "memory"])
        with pytest.raises(SystemExit) as exit_info:
            main()
    assert exit_info.value.code == 0
    captured = capsys.readouterr()
    rows = [line.split()[:2] for line in captured.out.splitlines()[2:]]
    assert rows == [["memory-remember", "2/2"], ["memory-recall", "2/2"]]
    assert "[4/4] memory-recall #2: " in captured.err
    assert "FAILED" not in captured.out
    report = parse_report("report.json", out.read_text())
    assert [(s.name, s.runs, s.median_turns) for s in report.scenarios] == [
        ("memory-remember", 2, 2),
        ("memory-recall", 2, 2),
    ]
    assert report.scenarios[1].tool_calls == {"mcp__lekas__memory_search": 2}


def test_a_regression_against_the_baseline_fails_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scenarios, baseline = checkout(tmp_path / "repo"), tmp_path / "baseline.json"
    with daemon(tmp_path / "good", remembering("turquoise-47")) as url:
        assert run_eval(arguments(url, scenarios, baseline, None, 30)) == 0
    with daemon(tmp_path / "bad", remembering("I do not know")) as url:
        assert run_eval(arguments(url, scenarios, None, baseline, 30)) == 1
    out = capsys.readouterr().out
    assert "REGRESSED memory-recall: newly fails: answer contains 'turquoise-47'" in out
    assert "REGRESSED memory-remember" not in out


def test_a_failed_check_without_a_baseline_fails_the_command(tmp_path: Path) -> None:
    with daemon(tmp_path / "home", remembering("I do not know")) as url:
        assert run_eval(arguments(url, checkout(tmp_path / "repo"), None, None, 30)) == 1


def test_a_run_over_its_time_is_stopped_on_the_daemon_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scenarios = checkout(tmp_path / "repo")
    with daemon(tmp_path / "home", hanging) as url:
        assert run_eval(arguments(url, scenarios, None, None, 0.3)) == 1
        states = {run.state for run in _SUMMARIES.validate_json(httpx.get(f"{url}/runs").text)}
    assert states == {"stopped"}
    assert "FAILED run finished ok (2x)" in capsys.readouterr().out


def test_a_daemon_that_is_not_running_stops_the_command_with_its_address(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    assert run_eval(arguments(url, checkout(tmp_path / "repo"), None, None, 5)) == 2
    assert f"daemon not reachable at {url}" in capsys.readouterr().err


def test_scenario_folders_are_checked(tmp_path: Path) -> None:
    scenarios = checkout(tmp_path / "repo")
    with pytest.raises(ScenarioError, match="no scenarios tagged 'browser'"):
        load_scenarios(scenarios, "browser")
    (scenarios / "copy.toml").write_text((scenarios / "memory_1_remember.toml").read_text())
    with pytest.raises(ScenarioError, match="two scenarios are named 'memory-remember'"):
        load_scenarios(scenarios, None)
