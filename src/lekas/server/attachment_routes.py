"""POST /attachments: the app uploads a file the owner picked, then names its id when it starts the run."""

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request

from lekas.core.attachments import Attachment, BadAttachmentName, file_name_of
from lekas.store.attachments import AttachmentStore, AttachmentTooLarge


def attachments_router(store: AttachmentStore) -> APIRouter:
    """The upload endpoint over the daemon's attachment folder."""
    router = APIRouter()

    @router.post(
        "/attachments",
        operation_id="uploadAttachment",
        status_code=201,
        description=(
            "The body is the file's raw bytes (not multipart). `X-Lekas-Filename` is the percent-encoded UTF-8 file "
            "name; `Content-Type` is its mime type. Start a run with the returned id in `attachments`."
        ),
        responses={400: {"description": "No usable file name."}, 413: {"description": "The file is over 50 MB."}},
    )
    async def upload_attachment(  # pyright: ignore[reportUnusedFunction] -- registered
        request: Request,
        x_lekas_filename: Annotated[str, Header()],
        content_type: Annotated[str, Header()] = "application/octet-stream",
    ) -> Attachment:
        try:
            name = file_name_of(x_lekas_filename)
        except (BadAttachmentName, UnicodeDecodeError) as error:
            raise HTTPException(400, str(error)) from error
        try:
            return await store.save(name, content_type, request.stream())
        except AttachmentTooLarge as error:
            raise HTTPException(413, str(error)) from error

    return router
