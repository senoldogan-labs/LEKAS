"""`lekasd eval`: run the scenarios of a folder against a daemon one at a time, print the table, write the JSON report
and fail on a regression against a baseline report."""

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from lekas.core.evals import (
    Report,
    RunResult,
    Scenario,
    ScenarioError,
    Tag,
    build_report,
    compare,
    parse_report,
    parse_scenario,
    score,
    select,
    table,
)
from lekas.evals.client import DaemonError, run_prompt

FIXTURES = ("tests", "fixtures", "browser")


class EvalArguments(argparse.Namespace):
    """The command line of `lekasd eval`, typed."""

    daemon: str
    scenarios: Path
    tag: Tag | None
    repeat: int
    out: Path | None
    baseline: Path | None
    ratio: float
    timeout: float


def load_scenarios(folder: Path, tag: Tag | None) -> list[Scenario]:
    """The scenarios of `folder/*.toml` in file-name order, restricted to `tag` when given."""
    paths = sorted(folder.glob("*.toml"))
    scenarios = [parse_scenario(str(path), path.read_text()) for path in paths]
    names = [s.name for s in scenarios]
    for name in sorted(set(names)):
        if names.count(name) > 1:
            message = f"{folder}: two scenarios are named {name!r}"
            raise ScenarioError(message)
    chosen = select(scenarios, tag)
    if not chosen:
        message = f"{folder}: no scenarios" + (f" tagged {tag!r}" if tag else "")
        raise ScenarioError(message)
    return chosen


def fixtures_url(scenarios_folder: Path) -> str:
    """The file:// URL of the repo's browser fixtures, found next to the scenarios folder (`evals/` and `tests/`)."""
    folder = scenarios_folder.resolve().parent.joinpath(*FIXTURES)
    if not folder.is_dir():
        message = f"fixtures folder {folder} not found; run `lekasd eval` on a checkout of the repo"
        raise ScenarioError(message)
    return folder.as_uri()


async def _results(args: EvalArguments, scenarios: list[Scenario], fixtures: str) -> list[RunResult]:
    results: list[RunResult] = []
    total = len(scenarios) * args.repeat
    async with httpx.AsyncClient(base_url=args.daemon, timeout=httpx.Timeout(30, read=None)) as client:
        for scenario in scenarios:  # one run at a time: the owner's plan has a limit
            for attempt in range(1, args.repeat + 1):
                events = await run_prompt(client, scenario.prompt.replace("{fixtures}", fixtures), args.timeout)
                result = score(scenario, events)
                results.append(result)
                verdict = "ok" if not result.failed else "FAILED " + "; ".join(f.check for f in result.failed)
                line = f"[{len(results)}/{total}] {scenario.name} #{attempt}: {result.total_s:.1f} s, {verdict}\n"
                sys.stderr.write(line)
    return results


def _regressed(args: EvalArguments, report: Report) -> bool:
    """Print the regressions against the baseline, if one is given; True when there are any."""
    if args.baseline is None:
        return False
    baseline = parse_report(str(args.baseline), args.baseline.read_text())
    found = compare(baseline, report, args.ratio)
    for regression in found:
        sys.stdout.write(f"REGRESSED {regression.scenario}: {'; '.join(regression.reasons)}\n")
    if not found:
        sys.stdout.write(f"no regression against {args.baseline}\n")
    return bool(found)


def run_eval(args: EvalArguments) -> int:
    """Run the eval and return the exit code: 0 when every run passed every check and nothing regressed against the
    baseline, 1 when a check failed or a scenario regressed, 2 when the daemon is unreachable."""
    scenarios = load_scenarios(args.scenarios, args.tag)
    try:
        results = asyncio.run(_results(args, scenarios, fixtures_url(args.scenarios)))
    except DaemonError as error:
        sys.stderr.write(f"eval stopped: {error}\n")
        return 2
    report = build_report(results)
    sys.stdout.write(table(report))
    if args.out is not None:
        args.out.write_text(report.model_dump_json(indent=2) + "\n")
    regressed = _regressed(args, report)
    return 1 if regressed or any(r.failed for r in results) else 0
