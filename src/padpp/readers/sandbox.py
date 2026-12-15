"""Reads a PDF in a process of its own, with a time limit and a memory ceiling.

Why: no check of the file's size can say what the file will cost to read. Compressed text can
be drawn a million times on one spot, a form can draw forms, a small number can move every
letter back onto the last. Each check that closes one of these leaves the next one open. So
whatever the checks let through is stopped from outside. This process is watched, and if it
runs for too long or holds too much memory it is killed, and the document is refused. Nothing
the file does can get past that.

The child is started with `spawn`, a fresh Python that shares nothing with the service, so a
runaway read cannot damage the service's memory and nothing leaks to it but the answer. The
answer goes back through a pipe. What the child says about an error is never passed on: only a
code, because a library's message may quote the document.

This uses `multiprocessing`, not `subprocess`: it starts our own code, not a program.
"""

import json
import math
import multiprocessing
import os
import sys
import threading
import time
from multiprocessing.connection import Connection

import psutil

from padpp.readers.base import PageWords, PdfReader, RawWord, ReadError
from padpp.readers.limits import Limits
from padpp.readers.quiet import silence_pdf_loggers, silence_this_process

# How often the parent looks at the child's memory. A child can take a few hundred megabytes
# in that time, so the ceiling is set well under what the machine can spare.
POLL_SECONDS = 0.1
# How often the child looks to see that its parent is still there.
PARENT_WATCH_SECONDS = 0.5
# Processor time beyond the time limit that the child is given before the system stops it.
CPU_GRACE_SECONDS = 5


def read_pdf_words(reader: PdfReader, data: bytes, limits: Limits) -> list[PageWords]:
    """The words of every page, or ReadError. Runs the guard and the reader in a child."""
    silence_pdf_loggers()
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(
        target=_work, args=(sender, reader, data, limits, os.getpid()), daemon=True
    )
    child.start()
    sender.close()  # the parent's copy, so that a dead child shows as a closed pipe
    try:
        return _wait(child, receiver, limits)
    finally:
        kill(child)
        receiver.close()


def cpu_limit(limits: Limits) -> int:
    """Seconds of processor time the child may use: the time limit and a little more."""
    return int(limits.max_seconds) + CPU_GRACE_SECONDS


def address_space_limit(limits: Limits) -> int | None:
    """The most address space the child may map, or None where the system does not keep to it.

    Only Linux does. On macOS the limit is not enforced, and setting it can stop the process
    from starting. It is set above the memory ceiling, because address space is more than
    memory in use, so the parent's polling stops an ordinary runaway first, and this stops one
    that is faster than the polling.
    """
    if not sys.platform.startswith("linux"):
        return None
    return 4 * limits.max_memory_bytes + 2 * 1024**3


def _stop_with_parent(parent: int) -> None:
    """Exit when the parent is gone. A killed parent cannot kill its child, and the child
    would run on, with nothing watching its time or its memory."""

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(PARENT_WATCH_SECONDS)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def limit_the_child(parent: int, limits: Limits) -> None:
    _stop_with_parent(parent)
    # A backstop if the parent is alive but not watching: the system ends a process that has
    # used this much processor time.
    try:
        import resource

        seconds = cpu_limit(limits)
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds + 1))
        space = address_space_limit(limits)
        if space is not None:
            resource.setrlimit(resource.RLIMIT_AS, (space, space))
    except (ImportError, ValueError, OSError):
        pass  # not every platform has it, and the parent's clock still runs


def _work(pipe: Connection, reader: PdfReader, data: bytes, limits: Limits, parent: int) -> None:
    """Runs in the child. Sends JSON: the pages, or an error code, and nothing else."""
    silence_this_process()
    limit_the_child(parent, limits)
    from padpp.readers.pdf_guard import check_pdf

    try:
        check_pdf(data, limits)
        answer = encode_pages(reader.read_words(data))
    except ReadError as error:
        answer = encode_error(error.code)
    except MemoryError:
        answer = encode_error("too_large")  # the address-space limit was reached
    except Exception:  # noqa: BLE001 - whatever the library raised, only a code leaves
        answer = encode_error("damaged_file")
    pipe.send_bytes(answer)


# ---- The answer ----
# JSON, not pickle. Unpickling runs whatever code the sender chose, and the child is the
# process that has just read a hostile file. The parent checks the shape of every field.

CODES = frozenset(
    {
        "unsupported_type",
        "damaged_file",
        "password_protected",
        "too_many_pages",
        "too_large",
        "empty_document",
    }
)
# More than a full 30 pages of words can come to.
MAX_ANSWER_BYTES = 128 * 1024 * 1024


def encode_error(code: str) -> bytes:
    return json.dumps({"error": code}).encode()


def encode_pages(pages: list[PageWords]) -> bytes:
    return json.dumps(
        {
            "pages": [
                {
                    "width": page.width,
                    "height": page.height,
                    "words": [
                        {"text": w.text, "box": list(w.box), "confidence": w.confidence}
                        for w in page.words
                    ],
                }
                for page in pages
            ]
        }
    ).encode()


def parse_answer(answer: bytes) -> list[PageWords]:
    """The pages in an answer, or ReadError: the child's code if it sent one, and
    `damaged_file` for anything that is not exactly what was asked for."""
    try:
        body = json.loads(answer)
        if isinstance(body, dict) and "error" in body:
            code = body["error"]
            raise ReadError(code if isinstance(code, str) and code in CODES else "damaged_file")
        return [_page(page) for page in body["pages"]]
    except ReadError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise ReadError("damaged_file") from None


def _number(value: object) -> float:
    # A bool is an int in Python, and NaN is not a place on a page.
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError("not a number")
    return float(value)


def _page(page: dict) -> PageWords:
    return PageWords(
        _number(page["width"]), _number(page["height"]), [_word(w) for w in page["words"]]
    )


def _word(word: dict) -> RawWord:
    text, box = word["text"], word["box"]
    if not isinstance(text, str) or not isinstance(box, list) or len(box) != 4:
        raise ValueError("not a word")
    left, top, right, bottom = (_number(edge) for edge in box)
    return RawWord(text, (left, top, right, bottom), _number(word["confidence"]))


def _wait(child: multiprocessing.Process, pipe: Connection, limits: Limits) -> list[PageWords]:
    return parse_answer(Watch(child, limits).message(pipe, MAX_ANSWER_BYTES))


class Watch:
    """Watches a child process for its time and its memory while the parent waits for it to
    speak. The clock starts when this is made, and covers every message asked for."""

    def __init__(self, child: multiprocessing.Process, limits: Limits):
        self.child, self.limits = child, limits
        self.watched = psutil.Process(child.pid)
        self.deadline = time.monotonic() + limits.max_seconds
        self.unreadable = 0  # looks at the child's memory that failed, one after another

    def message(self, pipe: Connection, longest: int) -> bytes:
        """The next message the child sends, or ReadError if it overruns a limit or dies."""
        while True:
            if pipe.poll(POLL_SECONDS):
                try:
                    return pipe.recv_bytes(longest)
                except (EOFError, OSError):
                    raise ReadError("damaged_file") from None
            if not self.child.is_alive():
                # It may have sent its answer and exited between the poll and now.
                if pipe.poll():
                    continue
                raise ReadError("damaged_file")
            used = _memory(self.watched)
            # One failed look may be the child ending. Two in a row, and we cannot say that its
            # memory is fine, so it is treated as too much: when unsure, refuse.
            self.unreadable = self.unreadable + 1 if used is None else 0
            if (
                time.monotonic() > self.deadline
                or self.unreadable >= 2
                or (used or 0) > self.limits.max_memory_bytes
            ):
                raise ReadError("too_large")


def _memory(process: psutil.Process) -> int | None:
    try:
        return process.memory_info().rss
    except psutil.Error:
        return None


def kill(child: multiprocessing.Process) -> None:
    if child.is_alive():
        child.kill()
    child.join()
    child.close()
