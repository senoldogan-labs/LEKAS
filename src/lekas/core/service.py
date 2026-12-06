"""The macOS LaunchAgent that keeps `lekasd` running while the owner is logged in: its typed config and plist."""

import plistlib
from pathlib import PurePosixPath

from pydantic import BaseModel, ConfigDict, field_validator

type PlistValue = str | bool | list[str] | dict[str, str] | dict[str, bool]


class ServiceConfig(BaseModel):
    """Everything launchd needs to run the daemon; every path is absolute because launchd resolves none."""

    model_config = ConfigDict(frozen=True)
    label: str
    program_arguments: tuple[str, ...]
    working_directory: PurePosixPath
    environment: dict[str, str]
    stdout_path: PurePosixPath
    stderr_path: PurePosixPath

    @field_validator("label")
    @classmethod
    def label_is_a_file_name(cls, label: str) -> str:
        """The label names the plist file and the launchctl target, so it is one word without a slash."""
        if not label or "/" in label or label != label.strip() or " " in label:
            message = f"service label must be a non-empty word without spaces or '/': {label!r}"
            raise ValueError(message)
        return label

    @field_validator("program_arguments")
    @classmethod
    def program_is_absolute(cls, arguments: tuple[str, ...]) -> tuple[str, ...]:
        """The program is an absolute path: launchd's PATH is minimal and would not find `uv`."""
        if not arguments or not arguments[0].startswith("/"):
            message = f"program_arguments must start with an absolute program path: {arguments!r}"
            raise ValueError(message)
        return arguments

    @field_validator("working_directory", "stdout_path", "stderr_path")
    @classmethod
    def path_is_absolute(cls, path: PurePosixPath) -> PurePosixPath:
        """launchd resolves relative paths against `/`, never against the repo."""
        if not path.is_absolute():
            message = f"service paths must be absolute: {str(path)!r}"
            raise ValueError(message)
        return path


def render_plist(config: ServiceConfig) -> bytes:
    """The LaunchAgent plist for `config`: starts at login, restarts only after a crash, runs in the GUI session."""
    document: dict[str, PlistValue] = {
        "Label": config.label,
        "ProgramArguments": list(config.program_arguments),
        "WorkingDirectory": str(config.working_directory),
        "EnvironmentVariables": dict(config.environment),
        "StandardOutPath": str(config.stdout_path),
        "StandardErrorPath": str(config.stderr_path),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Interactive",
    }
    return plistlib.dumps(document)
