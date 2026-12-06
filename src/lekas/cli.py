"""The `lekasd` command: serve the daemon, or print its OpenAPI contract."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import get_args

import uvicorn

from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import SharedChrome
from lekas.core.evals import Tag
from lekas.engine.inbox import Inboxes
from lekas.engine.tools import tool_runner
from lekas.evals.command import EvalArguments, run_eval
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.store.memory import MemoryStore

ENGINE_MODEL = "sonnet"


def lekas_home() -> Path:
    """The daemon's data folder: $LEKAS_HOME, or ~/Library/Application Support/LEKAS on the owner's Mac."""
    configured = os.environ.get("LEKAS_HOME")
    home = Path(configured) if configured else Path.home() / "Library" / "Application Support" / "LEKAS"
    (home / "work").mkdir(parents=True, exist_ok=True)
    return home


def engine_runner(home: Path, browsers: RunBrowsers, inboxes: Inboxes) -> Runner:
    """The runner that sends each prompt to the engine with LEKAS's tools, working in the home's `work` folder.

    Each run's browser is registered in `browsers` while the run is running; it reads steering from `inboxes`.
    """
    database = home / "lekas.sqlite3"

    def memory() -> MemoryStore:
        return MemoryStore(database)

    return tool_runner(
        SharedChrome(home / "browser" / "profile"), browsers, memory, home / "work", ENGINE_MODEL, inboxes
    )


def openapi_json() -> str:
    """The API contract as stable, sorted JSON text (committed as openapi.json)."""
    browsers, inboxes = RunBrowsers(), Inboxes()
    app = create_app(Path("contract-only"), engine_runner(Path("contract-only"), browsers, inboxes), browsers, inboxes)
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def serve(host: str, port: int) -> None:
    """Run the daemon's HTTP server until it is stopped."""
    home = lekas_home()
    browsers, inboxes = RunBrowsers(), Inboxes()
    uvicorn.run(create_app(home, engine_runner(home, browsers, inboxes), browsers, inboxes), host=host, port=port)


class Arguments(EvalArguments):
    """The parsed command line, typed."""

    command: str
    host: str
    port: int


def main() -> None:
    """Entry point of `lekasd`."""
    parser = argparse.ArgumentParser(prog="lekasd")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_parser = commands.add_parser("serve", help="run the daemon")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8790)  # Dot holds 8765, another local service 8780
    commands.add_parser("openapi", help="print the API contract")
    eval_parser = commands.add_parser("eval", help="run the live eval scenarios against a daemon")
    eval_parser.add_argument("--daemon", default="http://127.0.0.1:8790")
    eval_parser.add_argument("--scenarios", type=Path, default=Path("evals"))
    eval_parser.add_argument("--tag", choices=get_args(Tag))
    eval_parser.add_argument("--repeat", type=int, default=1)
    eval_parser.add_argument("--out", type=Path)
    eval_parser.add_argument("--baseline", type=Path)
    eval_parser.add_argument(
        "--ratio", type=float, default=1.25, help="a median this many times the baseline's regresses"
    )
    eval_parser.add_argument(
        "--timeout", type=float, default=300, help="seconds a scenario may run before it is stopped"
    )
    args = parser.parse_args(namespace=Arguments())
    if args.command == "serve":
        serve(args.host, args.port)
    elif args.command == "eval":
        sys.exit(run_eval(args))
    else:
        sys.stdout.write(openapi_json())
