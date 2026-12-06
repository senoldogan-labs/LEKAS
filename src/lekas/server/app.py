"""The FastAPI application of the daemon."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

from fastapi import FastAPI

from lekas.browser.registry import RunBrowsers
from lekas.core.models import Health, health_of
from lekas.engine.inbox import Inboxes
from lekas.server.attachment_routes import attachments_router
from lekas.server.hub import RunHub, Runner
from lekas.server.input_routes import input_router
from lekas.server.memory_routes import memory_router
from lekas.server.routes import Live, runs_router, steer_router
from lekas.server.screen_routes import screen_router
from lekas.server.takeover import release_before_stop, takeover_router
from lekas.store.attachments import AttachmentStore
from lekas.store.runs import RunStore


def create_app(
    home: Path, runner: Runner, browsers: RunBrowsers | None = None, inboxes: Inboxes | None = None
) -> FastAPI:
    """Build the daemon's API over the store in `home`. Its OpenAPI schema is the contract with the Apple apps.

    `browsers` is the registry the runner puts each running run's browser in; None is a daemon whose runs have none.
    `inboxes` are the runs' steering inboxes the runner reads; None makes the hub its own.
    """
    browsers = RunBrowsers() if browsers is None else browsers
    live = Live(hub=None, store=None)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with RunStore(home / "lekas.sqlite3") as store:
            hub = RunHub(store, runner, inboxes=inboxes)
            hub.add_stop_hook(lambda run_id: release_before_stop(hub, browsers, run_id))
            live.store, live.hub = store, hub
            yield

    app = FastAPI(title="LEKAS", version=version("lekas"), lifespan=lifespan)

    @app.get("/health", operation_id="getHealth")
    def get_health() -> Health:  # pyright: ignore[reportUnusedFunction] -- registered by the decorator
        return health_of(version("lekas"))

    attachments = AttachmentStore(home / "attachments")
    app.include_router(runs_router(live, attachments))
    app.include_router(attachments_router(attachments))
    app.include_router(steer_router(live))
    app.include_router(screen_router(live, browsers))
    app.include_router(takeover_router(live, browsers))
    app.include_router(input_router(live, browsers))
    app.include_router(memory_router(home / "lekas.sqlite3"))
    return app
