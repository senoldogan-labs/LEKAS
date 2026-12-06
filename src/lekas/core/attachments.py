"""Files the owner attaches to a message: their names, their limits, and how the model learns about them."""

import re
from urllib.parse import unquote

from pydantic import BaseModel, ConfigDict

MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024
MAX_ATTACHMENTS_PER_RUN = 20
_MAX_NAME_LENGTH = 255  # the longest file name APFS takes
_ID = re.compile(r"att_[0-9a-f]{32}")


class Attachment(BaseModel):
    """One uploaded file, as the API reports it."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    mime: str
    size: int


class BadAttachmentName(ValueError):
    """The upload's file name is missing or is not a plain file name."""


def file_name_of(header: str) -> str:
    """The plain file name in a percent-encoded `X-Lekas-Filename` header; no folders, no hidden dot names."""
    name = unquote(header, errors="strict").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name.startswith(".") or "\x00" in name or len(name) > _MAX_NAME_LENGTH:
        message = f"X-Lekas-Filename must be a plain file name, got {header!r}"
        raise BadAttachmentName(message)
    return name


def is_attachment_id(text: str) -> bool:
    """Whether `text` has the shape of an attachment id (so it can never name a path outside the store)."""
    return _ID.fullmatch(text) is not None


def prompt_with(prompt: str, files: list[tuple[Attachment, str]]) -> str:
    """The prompt the model gets: the owner's words, then the attached files with their paths on this Mac."""
    if not files:
        return prompt
    lines = [f"- {path} ({attachment.mime}, {attachment.size} bytes)" for attachment, path in files]
    return "\n".join([prompt, "", "The owner attached these files (read them from these paths):", *lines])
