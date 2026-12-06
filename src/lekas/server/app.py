"""The FastAPI application of the daemon."""

from importlib.metadata import version

from fastapi import FastAPI

from lekas.core.models import Health, health_of


def create_app() -> FastAPI:
    """Build the daemon's API. The OpenAPI schema of this app is the contract with the Apple apps."""
    app = FastAPI(title="LEKAS", version=version("lekas"))

    @app.get("/health", operation_id="getHealth")
    def get_health() -> Health:  # pyright: ignore[reportUnusedFunction] -- registered by the decorator
        return health_of(version("lekas"))

    return app
