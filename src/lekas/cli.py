"""The `lekasd` command: serve the daemon, or print its OpenAPI contract."""

import argparse
import json
import sys

import uvicorn

from lekas.server.app import create_app


def openapi_json() -> str:
    """The API contract as stable, sorted JSON text (committed as openapi.json)."""
    return json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"


def serve(host: str, port: int) -> None:
    """Run the daemon's HTTP server until it is stopped."""
    uvicorn.run(create_app(), host=host, port=port)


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
    serve_parser.add_argument("--port", type=int, default=8765)
    commands.add_parser("openapi", help="print the API contract")
    args = parser.parse_args(namespace=Arguments())
    if args.command == "serve":
        serve(args.host, args.port)
    else:
        sys.stdout.write(openapi_json())
