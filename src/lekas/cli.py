"""The `lekasd` command: serve the daemon, or print its OpenAPI contract."""

import argparse
import json
import os
import sys
from pathlib import Path

import uvicorn

from lekas.browser.shared import SharedChrome
from lekas.engine.tools import tool_runner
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


def engine_runner(home: Path) -> Runner:
    """The runner that sends each prompt to the engine with LEKAS's tools, working in the home's `work` folder."""
    database = home / "lekas.sqlite3"

    def memory() -> MemoryStore:
        return MemoryStore(database)

    return tool_runner(SharedChrome(home / "browser" / "profile"), memory, home / "work", ENGINE_MODEL)


def openapi_json() -> str:
    """The API contract as stable, sorted JSON text (committed as openapi.json)."""
    app = create_app(Path("contract-only"), engine_runner(Path("contract-only")))
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def serve(host: str, port: int) -> None:
    """Run the daemon's HTTP server until it is stopped."""
    home = lekas_home()
    uvicorn.run(create_app(home, engine_runner(home)), host=host, port=port)


class Arguments(argparse.Namespace):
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
    serve_parser.add_argument("--port", type=int, default=8780)  # Dot still holds 8765
    commands.add_parser("openapi", help="print the API contract")
    args = parser.parse_args(namespace=Arguments())
    if args.command == "serve":
        serve(args.host, args.port)
    else:
        sys.stdout.write(openapi_json())
