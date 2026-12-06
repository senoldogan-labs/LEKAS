"""Test guards: every test runs against a throwaway LEKAS home, never the owner's live data."""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def throwaway_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point LEKAS_HOME at a fresh temp folder for each test and refuse anything else."""
    home = tmp_path / "lekas-home"
    home.mkdir()
    monkeypatch.setenv("LEKAS_HOME", str(home))
    yield home
    live = Path(os.environ["LEKAS_HOME"]).resolve()
    if not live.is_relative_to(Path(tempfile.gettempdir()).resolve()) and not live.is_relative_to(tmp_path):
        message = f"LEKAS_HOME left the temp folder during the test: {live}"
        raise AssertionError(message)
