"""The web routes. Errors are `{"error": "<code>"}` and nothing else, and no log line holds a
value, a file name or an exception message."""

import time

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException, MultiPartParser

from padpp.api.auth import ApiError, requires
from padpp.api.metrics import render
from padpp.api.reading import VaultExpired, VaultUnreadable, load_document
from padpp.api.uploads import Refused, accept
from padpp.logs import log_event
from padpp.services import Services
from padpp.storage.retention import erase_by_id, erase_document

# The parts of a multipart body other than the file: a few headers and the boundaries.
BODY_SLACK = 64 * 1024
STATUS_CODES = {
    400: "invalid_request",
    401: "invalid_key",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    411: "length_required",
    410: "expired",
    413: "too_large",
    415: "unsupported_type",
    422: "invalid_request",
}


class ErasureRequest(BaseModel):
    kind: str
    value: str


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


class _Log:
    """One line for each request, and one for a crash, with the type of error and nothing else.
    Written as a plain ASGI wrapper, so that nothing, not even the server, prints a traceback
    (an exception's message may hold a value)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, status, sent = time.monotonic(), 500, False

        async def watching(message):
            nonlocal status, sent
            if message["type"] == "http.response.start":
                status, sent = message["status"], True
            await send(message)

        try:
            await self.app(scope, receive, watching)
        except Exception as crash:  # noqa: BLE001 - nothing is allowed to escape with its message
            log_event("request_failed", "error", error=type(crash).__name__)
            if not sent:
                await _error(500, "internal_error")(scope, receive, watching)
        route = scope.get("route")
        log_event(
            "request",
            method=scope["method"],
            # The template, never the path: the path holds a document's ID.
            route=getattr(route, "path", "unmatched"),
            status_code=status,
            ms=int((time.monotonic() - started) * 1000),
            role=scope.get("state", {}).get("role"),
        )


def create_app(services: Services) -> FastAPI:
    # No interactive docs: they load scripts from the internet, and nobody needs them here.
    app = FastAPI(title="padpp", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(_Log)
    settings = services.settings
    viewer = Depends(requires(settings, "viewer"))
    privileged = requires(settings, "privileged")

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError):
        return _error(error.status, error.code)

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return _error(error.status_code, STATUS_CODES.get(error.status_code, "error"))

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _error_: RequestValidationError):
        # FastAPI's own reply repeats the input it did not like. Ours says only that it is wrong.
        return _error(422, "invalid_request")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics():
        # No key, like /health: counts only, for a monitoring tool.
        return PlainTextResponse(render(services))

    @app.post("/documents", status_code=202)
    async def upload(request: Request, _role: str = viewer):
        data, name = await _read_upload(request, services.tools.limits.max_bytes)
        try:
            accepted = accept(services, data, name)
        except Refused as refused:
            raise ApiError(refused.status, refused.code) from None
        status = services.documents.status(accepted.document_id)
        if accepted.new:
            return {"document_id": accepted.document_id, "status": status}
        return JSONResponse(
            {"document_id": accepted.document_id, "status": status}, status_code=200
        )

    @app.get("/documents/{document_id}")
    def read(request: Request, document_id: str, rehydrate: bool = False):
        # Checked before anything is looked up, so a viewer learns nothing about the document.
        role = privileged(request) if rehydrate else requires(settings, "viewer")(request)
        try:
            body = load_document(services, document_id, role if rehydrate else None)
        except VaultExpired:
            raise ApiError(410, "expired") from None
        except VaultUnreadable:
            raise ApiError(500, "vault_unreadable") from None
        if body is None:
            raise ApiError(404, "not_found")
        return body

    @app.delete("/documents/{document_id}")
    def erase(document_id: str, _role: str = Depends(requires(settings, "admin"))):
        if not erase_document(services, document_id):
            raise ApiError(404, "not_found")
        return {"erased": 1}

    @app.post("/erasure-requests")
    def erase_by_value(request: ErasureRequest, _role: str = Depends(requires(settings, "admin"))):
        # The ID is in the body, so it is never in a web address, and so never in a log.
        try:
            erased = erase_by_id(services, request.kind, request.value)
        except ValueError:
            raise ApiError(422, "invalid_request") from None
        return {"erased": erased}

    return app


async def _read_upload(request: Request, limit: int) -> tuple[bytes, str]:
    """The file in the request and its name, held in memory.

    The size is counted as the body arrives. The Content-Length header is only what the client
    says, and a server may pass on a small one with a body that is much bigger (a request with
    both Content-Length and Transfer-Encoding: chunked, where the chunks win). So a request with a
    Transfer-Encoding header is refused outright, and the stream is cut as soon as it has passed
    the limit plus the allowance for the multipart framing.
    """
    if "transfer-encoding" in request.headers:
        raise ApiError(411, "length_required")  # we need a plain Content-Length to be sure
    length = request.headers.get("content-length")
    if length is None or not length.isdigit():
        raise ApiError(411, "length_required")  # a body of unknown size cannot be limited
    allowed = limit + BODY_SLACK
    if int(length) > allowed:
        raise ApiError(413, "too_large")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise ApiError(400, "invalid_request")

    async def counted():
        seen = 0
        async for piece in request.stream():
            seen += len(piece)
            if seen > allowed:
                raise ApiError(413, "too_large")
            yield piece

    parser = MultiPartParser(request.headers, counted(), max_files=1, max_fields=8)
    # Starlette moves a file part over 1 MB into a temporary file. Ours may not touch the disk
    # unsealed. The body can never pass `allowed`, so a part can never pass this either.
    parser.spool_max_size = allowed + 1
    try:
        form = await parser.parse()
    except MultiPartException:
        raise ApiError(400, "invalid_request") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise ApiError(400, "no_file")
        return await file.read(), file.filename or ""
    finally:
        await form.close()
