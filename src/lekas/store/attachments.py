"""Uploaded files on disk: `<home>/attachments/<id>/<name>` with the file's description next to it."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from lekas.core.attachments import MAX_ATTACHMENT_BYTES, Attachment, is_attachment_id

_META = ".attachment.json"  # uploads never start with a dot, so no upload can take this name


class AttachmentTooLarge(ValueError):
    """The upload went over MAX_ATTACHMENT_BYTES; nothing of it is kept."""


class UnknownAttachment(LookupError):
    """No upload has this id."""


class AttachmentStore:
    """The folder of uploaded files (an adapter over the file system)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    async def save(self, name: str, mime: str, chunks: AsyncIterator[bytes]) -> Attachment:
        """Write the upload's bytes as they arrive and return its description; AttachmentTooLarge over the limit."""
        attachment_id = f"att_{uuid.uuid4().hex}"
        folder = self._root / attachment_id
        folder.mkdir(parents=True)
        try:
            size = await _write(folder / name, chunks)
        except AttachmentTooLarge:
            (folder / name).unlink()
            folder.rmdir()
            raise
        attachment = Attachment(id=attachment_id, name=name, mime=mime, size=size)
        (folder / _META).write_text(attachment.model_dump_json())
        return attachment

    def find(self, ids: list[str]) -> list[tuple[Attachment, str]]:
        """Each id's description and the absolute path of its file; UnknownAttachment for the first missing one."""
        found: list[tuple[Attachment, str]] = []
        for attachment_id in ids:
            meta = self._root / attachment_id / _META
            if not is_attachment_id(attachment_id) or not meta.is_file():
                message = f"unknown attachment {attachment_id}"
                raise UnknownAttachment(message)
            attachment = Attachment.model_validate_json(meta.read_text())
            found.append((attachment, str((meta.parent / attachment.name).resolve())))
        return found


async def _write(path: Path, chunks: AsyncIterator[bytes]) -> int:
    """Write the chunks to `path` and return the byte count; AttachmentTooLarge once it passes the limit."""
    size = 0
    with path.open("wb") as file:
        async for chunk in chunks:
            size += len(chunk)
            if size > MAX_ATTACHMENT_BYTES:
                message = f"{path.name} is over {MAX_ATTACHMENT_BYTES} bytes"
                raise AttachmentTooLarge(message)
            file.write(chunk)
    return size
