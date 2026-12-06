"""The LaunchAgent plist, rendered from a typed config and parsed back."""

import plistlib
from pathlib import PurePosixPath

import pytest
from pydantic import ValidationError

from lekas.core.service import ServiceConfig, render_plist


def config() -> ServiceConfig:
    return ServiceConfig(
        label="dev.lekas.daemon",
        program_arguments=("/opt/homebrew/bin/uv", "run", "--project", "/Users/owner/LEKAS", "lekasd", "serve"),
        working_directory=PurePosixPath("/Users/owner/LEKAS"),
        environment={"LEKAS_HOME": "/Users/owner/Library/Application Support/LEKAS"},
        stdout_path=PurePosixPath("/Users/owner/Library/Logs/LEKAS/lekasd.out.log"),
        stderr_path=PurePosixPath("/Users/owner/Library/Logs/LEKAS/lekasd.err.log"),
    )


def test_plist_runs_at_login_and_restarts_only_after_a_crash() -> None:
    assert plistlib.loads(render_plist(config())) == {
        "Label": "dev.lekas.daemon",
        "ProgramArguments": ["/opt/homebrew/bin/uv", "run", "--project", "/Users/owner/LEKAS", "lekasd", "serve"],
        "WorkingDirectory": "/Users/owner/LEKAS",
        "EnvironmentVariables": {"LEKAS_HOME": "/Users/owner/Library/Application Support/LEKAS"},
        "StandardOutPath": "/Users/owner/Library/Logs/LEKAS/lekasd.out.log",
        "StandardErrorPath": "/Users/owner/Library/Logs/LEKAS/lekasd.err.log",
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Interactive",
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("program_arguments", ("uv", "run", "lekasd")),
        ("working_directory", PurePosixPath("LEKAS")),
        ("stdout_path", PurePosixPath("Library/Logs/lekasd.out.log")),
        ("label", "dev/lekas"),
    ],
)
def test_config_refuses_what_launchd_would_resolve_wrongly(field: str, value: object) -> None:
    with pytest.raises(ValidationError, match=field):
        ServiceConfig.model_validate({**config().model_dump(), field: value})
