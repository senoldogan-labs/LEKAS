"""Typed models shared by the daemon's API and its logic."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Health(BaseModel):
    """The daemon's answer to a liveness check."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]
    version: str
    attachments: bool  # POST /attachments and `attachments` on POST /runs work


def health_of(version: str) -> Health:
    """The health of a daemon that answers at all: it is up and reports its version."""
    return Health(status="ok", version=version, attachments=True)
