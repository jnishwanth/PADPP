"""Takes jobs from the queue, one at a time.

A job that crashes (the pipeline raised an error, or the worker died) is tried again, up to
three times in all, with a longer wait each time. A job that ends with an error code, such as
`damaged_file`, fails at once: trying again would give the same answer. Every job has a time
limit.
"""

import os
import signal
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

from padpp.logs import log_event, setup
from padpp.pipeline import Pipeline, StepFailed
from padpp.readers.base import ReadError
from padpp.services import Services, build_services
from padpp.settings import Settings
from padpp.storage.retention import sweep

MAX_TRIES = 3
# After a crash, the wait before the next try: 30 seconds, then a minute (a third crash gives up).
FIRST_WAIT_SECONDS = 30
# A job still "running" this long after its time limit belongs to a worker that has died.
STALE_GRACE_SECONDS = 60
IDLE_SECONDS = 0.5
# Expired originals and vaults are removed when the worker starts and this often after.
SWEEP_MINUTES = 10


class JobTimeout(BaseException):
    """Not an Exception, so that no `except Exception` in a step swallows it."""


@contextmanager
def time_limit(seconds: float):
    """Raise JobTimeout in this thread when the time is up.

    It uses a timer signal, which works only in a process's main thread, and which Python can act
    on only between its own steps: a single long call into a C library is not interrupted. The
    PDF reader, the part most likely to run long, has its own limit in a child process.
    """
    if threading.current_thread() is not threading.main_thread() or not hasattr(
        signal, "setitimer"
    ):
        yield
        return

    def stop(_signal, _frame):
        raise JobTimeout

    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _hidden_in(trace: list[dict]) -> int:
    """How many personal values the clean step hid, from its record of them by kind."""
    return sum(sum(step.get("hidden", {}).values()) for step in trace)


class Worker:
    def __init__(self, services: Services, pipeline: Pipeline | None = None):
        self.services = services
        self.pipeline = pipeline or Pipeline(services)

    def run_once(self) -> bool:
        """Do one job if one is ready. Returns whether there was one."""
        services = self.services
        documents, limit = services.documents, services.settings.job_seconds
        claim = documents.claim(stale_seconds=limit + STALE_GRACE_SECONDS, max_tries=MAX_TRIES)
        if claim is None:
            return False
        document_id, attempt = claim.document_id, claim.attempt
        if claim.exhausted:
            documents.count("documents_failed")
            log_event("job_failed", "error", document_id=document_id, error="processing_failed")
            return True
        started = time.monotonic()
        try:
            with time_limit(limit):
                result = self.pipeline.process(document_id)
            documents.finish(
                document_id,
                result.to_json(private=True),
                str(result.document_type),
                str(result.sensitivity),
            )
            documents.count("documents_completed")
            documents.count("redactions", _hidden_in(result.trace))
            log_event(
                "job_done",
                document_id=document_id,
                status="completed",
                document_type=str(result.document_type),
                sensitivity_level=str(result.sensitivity),
                attempt=attempt,
                ms=int((time.monotonic() - started) * 1000),
            )
        except ReadError as error:
            self._give_up(document_id, error.code, "read", attempt)
        except JobTimeout:
            self._give_up(document_id, "timed_out", "job", attempt)
        except StepFailed as crash:
            self._crashed(document_id, crash.step, crash.error, attempt)
        except Exception as crash:  # noqa: BLE001 - outside a step: still only the type is kept
            self._crashed(document_id, "job", type(crash).__name__, attempt)
        return True

    def _give_up(self, document_id: str, code: str, step: str, attempt: int) -> None:
        self.services.documents.fail(document_id, code)
        self.services.documents.count("documents_failed")
        log_event(
            "job_failed", "error", document_id=document_id, step=step, error=code, attempt=attempt
        )

    def _crashed(self, document_id: str, step: str, error: str, attempt: int) -> None:
        log_event(
            "step_failed", "error", document_id=document_id, step=step, error=error, attempt=attempt
        )
        if attempt >= MAX_TRIES:
            self._give_up(document_id, "processing_failed", step, attempt)
        else:
            self.services.documents.retry_later(
                document_id, FIRST_WAIT_SECONDS * 2 ** (attempt - 1)
            )

    def _load_the_finder(self) -> None:
        """Load the detector models now, before the first job and outside its time limit: they
        take seconds and several gigabytes. If it cannot be done, the jobs try again and fail
        as they would have, with only the type of the error logged."""
        try:
            self.services.finder  # noqa: B018  asking for it is what loads it
        except Exception as crash:  # noqa: BLE001 - say what kind, never what it said
            log_event("worker_error", "error", error=type(crash).__name__)

    def _sweep(self) -> None:
        sweep(self.services, self.services.clock())

    def _sweep_if_due(self, due: datetime | None) -> datetime:
        """Sweep if `due` has come (or never was set), and return when the next one is due. That
        is set first, so a sweep that crashes is tried again in ten minutes, not at once."""
        now = self.services.clock()
        if due is not None and now < due:
            return due
        try:
            self._sweep()
        except Exception as crash:  # noqa: BLE001 - say what kind, never what it said
            log_event("worker_error", "error", error=type(crash).__name__)
        return now + timedelta(minutes=SWEEP_MINUTES)

    def run_forever(self, parent: int | None = None) -> None:
        """Until the process that started this one is gone (it cannot kill us if it was killed)."""
        self.services.documents.requeue_running()
        self._load_the_finder()
        due = None
        while parent is None or os.getppid() == parent:
            due = self._sweep_if_due(due)
            try:
                if self.run_once():
                    continue
            except Exception as crash:  # noqa: BLE001 - say what kind, never what it said
                log_event("worker_error", "error", error=type(crash).__name__)
            self.services.sleep(IDLE_SECONDS)


def run_worker(settings: Settings, parent: int) -> None:
    """The worker process. Builds its own services: nothing is shared with the API process.

    A Ctrl-C in a terminal goes to every process in the group, this one included. The parent
    stops the worker, so this one ignores it. Whatever else ends the process is logged as the
    type of the error and nothing more: left alone, `multiprocessing` prints the traceback in
    plain text, with the error's message, which may quote a document.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        setup()
        Worker(build_services(settings)).run_forever(parent)
    except BaseException as crash:  # noqa: BLE001 - only the type is kept
        try:
            log_event("worker_failed", "error", error=type(crash).__name__)
        finally:
            os._exit(1)  # no traceback, and no cleanup that could print one
