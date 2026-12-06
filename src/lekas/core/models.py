"""Typed models shared by the daemon's API and its logic."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

API_VERSION = 1  # the contract version of the daemon's API; an app built for another one says so


class Health(BaseModel):
    """The daemon's answer to a liveness check."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]
    version: str
    api_version: int  # API_VERSION: apps check it before they read events
    attachments: bool  # POST /attachments and `attachments` on POST /runs work


def health_of(version: str) -> Health:
    """The health of a daemon that answers at all: it is up and reports its version."""
    return Health(status="ok", version=version, api_version=API_VERSION, attachments=True)
