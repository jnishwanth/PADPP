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

import multiprocessing
import time
from multiprocessing.connection import Connection

import psutil

from padpp.readers.base import PageWords, PdfReader, ReadError
from padpp.readers.limits import Limits

# How often the parent looks at the child's memory. A child can take a few hundred megabytes
# in that time, so the ceiling is set well under what the machine can spare.
POLL_SECONDS = 0.1


def read_pdf_words(reader: PdfReader, data: bytes, limits: Limits) -> list[PageWords]:
    """The words of every page, or ReadError. Runs the guard and the reader in a child."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(target=_work, args=(sender, reader, data, limits), daemon=True)
    child.start()
    sender.close()  # the parent's copy, so that a dead child shows as a closed pipe
    try:
        return _wait(child, receiver, limits)
    finally:
        _kill(child)
        receiver.close()


def _work(pipe: Connection, reader: PdfReader, data: bytes, limits: Limits) -> None:
    """Runs in the child. Sends ("ok", words) or ("error", code), and nothing else."""
    from padpp.readers.pdf_guard import check_pdf

    try:
        check_pdf(data, limits)
        answer: tuple = ("ok", reader.read_words(data))
    except ReadError as error:
        answer = ("error", error.code)
    except Exception:  # noqa: BLE001 - whatever the library raised, only a code leaves
        answer = ("error", "damaged_file")
    pipe.send(answer)


def _wait(child: multiprocessing.Process, pipe: Connection, limits: Limits) -> list[PageWords]:
    watched = psutil.Process(child.pid)
    deadline = time.monotonic() + limits.max_seconds
    while True:
        if pipe.poll(POLL_SECONDS):
            try:
                kind, value = pipe.recv()
            except (EOFError, OSError):
                raise ReadError("damaged_file") from None
            if kind == "ok":
                return value
            raise ReadError(value)
        if not child.is_alive():
            # It may have sent its answer and exited between the poll and now.
            if pipe.poll():
                continue
            raise ReadError("damaged_file")
        if time.monotonic() > deadline or _memory(watched) > limits.max_memory_bytes:
            raise ReadError("too_large")


def _memory(process: psutil.Process) -> int:
    try:
        return process.memory_info().rss
    except psutil.Error:
        return 0  # it has just ended: the next look at `is_alive` will see it


def _kill(child: multiprocessing.Process) -> None:
    if child.is_alive():
        child.kill()
    child.join()
    child.close()
