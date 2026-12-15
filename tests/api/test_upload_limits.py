"""The 20 MB cap and the rule that an upload never touches the disk, with a body that lies about
its size. These call the app directly, below the web server, so that the test says exactly what
the server passed on: a small Content-Length, and a body that is much bigger."""

import asyncio
import dataclasses
import tempfile

import pytest

from padpp.api.app import BODY_SLACK, create_app

MB = 1024 * 1024
BOUNDARY = "XyZ"
HEAD = (
    f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
    "Content-Type: application/pdf\r\n\r\n%PDF-1.4\n"
).encode()
TAIL = f"\r\n--{BOUNDARY}--\r\n".encode()


@pytest.fixture
def never_to_disk(monkeypatch):
    """Any move of an upload from memory to a temp file fails the test, and is noted."""
    rolled = []

    def forbidden(self):
        rolled.append(self._max_size)
        raise AssertionError("an upload went to a temporary file")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", forbidden)
    return rolled


def body_of(megabytes: int):
    """A multipart body in 1 MB pieces: the file part's head, the data, the tail."""
    return [HEAD, *([b"x" * MB] * megabytes), TAIL]


def post(app, key, chunks, *, headers=()):
    """One request into the app. Returns the status, the reply, and how many bytes of the body
    the app asked for before it answered."""
    wanted = {"bytes": 0}
    pieces = iter(chunks)
    sent = []

    async def receive():
        piece = next(pieces, None)
        if piece is None:
            return {"type": "http.request", "body": b"", "more_body": False}
        wanted["bytes"] += len(piece)
        return {"type": "http.request", "body": piece, "more_body": True}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": "/documents",
        "raw_path": b"/documents",
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "server": ("test", 80),
        "client": ("test", 1),
        "headers": [
            (b"host", b"test"),
            (b"x-api-key", key.encode()),
            (b"content-type", f"multipart/form-data; boundary={BOUNDARY}".encode()),
            *[(name.encode(), value.encode()) for name, value in headers],
        ],
    }
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    reply = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], reply, wanted["bytes"]


@pytest.fixture
def app(services):
    return create_app(services)


def test_a_body_bigger_than_its_content_length_is_stopped_part_way(app, env, never_to_disk):
    """What h11 lets through: Content-Length 1000, and a chunked body of 23 MB."""
    status, reply, wanted = post(
        app, env["PADPP_VIEWER_KEY"], body_of(23), headers=[("content-length", "1000")]
    )
    assert (status, reply) == (413, b'{"error":"too_large"}')
    assert wanted <= 20 * MB + BODY_SLACK + MB  # not read to the end: one piece past the line
    assert never_to_disk == []


def test_the_count_is_of_what_arrives_not_of_what_the_header_says(app, env, never_to_disk):
    status, _, wanted = post(
        app, env["PADPP_VIEWER_KEY"], body_of(40), headers=[("content-length", "1")]
    )
    assert status == 413 and wanted < 22 * MB


def test_a_chunked_request_is_refused_before_any_of_it_is_read(app, env, never_to_disk):
    status, reply, wanted = post(
        app,
        env["PADPP_VIEWER_KEY"],
        body_of(2),
        headers=[("transfer-encoding", "chunked"), ("content-length", "1000")],
    )
    assert (status, reply) == (411, b'{"error":"length_required"}')
    assert wanted == 0


def test_a_request_with_no_content_length_is_refused(app, env):
    status, reply, wanted = post(app, env["PADPP_VIEWER_KEY"], body_of(1))
    assert (status, reply) == (411, b'{"error":"length_required"}') and wanted == 0


def test_a_content_length_over_the_limit_is_refused_before_the_body_is_read(app, env):
    too_big = str(20 * MB + BODY_SLACK + 1)
    status, reply, wanted = post(
        app, env["PADPP_VIEWER_KEY"], body_of(2), headers=[("content-length", too_big)]
    )
    assert (status, reply) == (413, b'{"error":"too_large"}') and wanted == 0


def test_the_key_is_checked_before_a_byte_of_the_body_is_read(app):
    status, _, wanted = post(app, "not-a-key", body_of(2), headers=[("content-length", "5")])
    assert status == 401 and wanted == 0


def test_an_honest_upload_over_one_megabyte_stays_in_memory(app, env, never_to_disk):
    data = body_of(3)
    length = str(sum(map(len, data)))
    status, reply, _ = post(
        app, env["PADPP_VIEWER_KEY"], data, headers=[("content-length", length)]
    )
    assert status == 202 and b"document_id" in reply


def test_the_memory_limit_follows_the_size_limit_and_is_not_a_number_of_its_own(
    services, env, never_to_disk
):
    """With a limit of 30 MB an upload of 25 MB is allowed, and must not be moved to a file at
    the 21 MB an earlier version had written in."""
    services.tools = dataclasses.replace(
        services.tools, limits=dataclasses.replace(services.tools.limits, max_bytes=30 * MB)
    )
    data = body_of(25)
    length = str(sum(map(len, data)))
    status, reply, _ = post(
        create_app(services), env["PADPP_VIEWER_KEY"], data, headers=[("content-length", length)]
    )
    assert status == 202, reply
    assert never_to_disk == []
