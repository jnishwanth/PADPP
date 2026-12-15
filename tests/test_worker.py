import time
from contextlib import closing

from padpp.api.uploads import accept
from padpp.readers.base import ReadError
from padpp.results import Result
from padpp.worker import MAX_TRIES, Worker
from synthetic.generate import make


def upload(services, sample, name="a.pdf"):
    return accept(services, sample.data, name).document_id


def state(services, document_id):
    return services.documents.status(document_id)


class Broken:
    """A pipeline that crashes every time, and counts."""

    def __init__(self):
        self.calls = 0

    def process(self, document_id):
        from padpp.pipeline import StepFailed

        self.calls += 1
        raise StepFailed("rules", "ValueError")


def test_run_once_does_one_queued_job_and_says_whether_it_did(services):
    worker = Worker(services)
    assert worker.run_once() is False  # nothing waiting
    document_id = upload(services, make("bill_bescom", 1))
    assert state(services, document_id) == "queued"
    assert worker.run_once() is True
    assert state(services, document_id) == "completed"
    assert worker.run_once() is False


def test_the_result_is_saved_for_the_api_to_read(services):
    document_id = upload(services, make("bill_bescom", 1))
    Worker(services).run_once()
    body = services.documents.load_result(document_id)
    assert body["document_type"] == "EB_BILL"
    assert Result.from_json(body).fields["consumer_name"].token == "<PERSON_1>"
    assert services.documents.type_and_level(document_id) == ("EB_BILL", "CONFIDENTIAL")


def test_one_job_at_a_time_oldest_first(services):
    first = upload(services, make("bill_bescom", 1))
    second = upload(services, make("bill_bescom", 2))
    worker = Worker(services)
    worker.run_once()
    assert (state(services, first), state(services, second)) == ("completed", "queued")


def test_an_unfinished_job_is_retried_three_times(services, clock):
    broken = Broken()
    worker = Worker(services, pipeline=broken)
    document_id = upload(services, make("bill_bescom", 1))
    for _ in range(4):
        worker.run_once()
        clock.add(minutes=10)
    assert broken.calls == MAX_TRIES == 3
    assert state(services, document_id) == "failed"
    assert services.documents.error(document_id) == "processing_failed"


def test_a_job_that_crashed_waits_before_it_is_tried_again(services, clock):
    broken = Broken()
    worker = Worker(services, pipeline=broken)
    upload(services, make("bill_bescom", 1))
    assert worker.run_once() is True and broken.calls == 1
    assert worker.run_once() is False and broken.calls == 1  # not yet
    clock.add(minutes=10)
    assert worker.run_once() is True and broken.calls == 2


def test_a_job_that_ends_with_an_error_code_fails_at_once_and_is_not_queued_again(services, clock):
    class Refused:
        calls = 0

        def process(self, document_id):
            Refused.calls += 1
            raise ReadError("password_protected")

    worker = Worker(services, pipeline=Refused())
    document_id = upload(services, make("bill_bescom", 1))
    assert worker.run_once() is True
    assert state(services, document_id) == "failed"
    assert services.documents.error(document_id) == "password_protected"
    clock.add(days=1)
    assert worker.run_once() is False and Refused.calls == 1


def test_a_damaged_file_fails_with_its_code_through_the_real_pipeline(services):
    sample = make("bill_bescom", 1)
    document_id = accept(services, sample.data[: len(sample.data) // 2], "x.pdf").document_id
    Worker(services).run_once()
    assert state(services, document_id) == "failed"
    assert services.documents.error(document_id) == "damaged_file"


def test_a_crash_is_recovered_after_the_worker_died_mid_job(services, clock):
    """A job still 'running' long after it started belonged to a worker that is gone."""
    document_id = upload(services, make("bill_bescom", 1))
    assert services.documents.claim() is not None  # started, never finished
    worker = Worker(services)
    assert worker.run_once() is False  # recently started: another worker may be on it
    clock.add(seconds=services.settings.job_seconds + 120)
    assert worker.run_once() is True
    assert state(services, document_id) == "completed"


def test_a_job_that_keeps_dying_is_given_up_after_three_tries(services, clock):
    document_id = upload(services, make("bill_bescom", 1))
    worker = Worker(services, pipeline=Broken())
    for _ in range(MAX_TRIES):
        services.documents.claim()  # a worker took it and died: no result, no failure
        clock.add(seconds=services.settings.job_seconds + 120)
    assert worker.run_once() is True  # it is found to have used its tries
    assert state(services, document_id) == "failed"
    assert services.documents.error(document_id) == "processing_failed"


def test_a_slow_job_is_stopped_at_its_time_limit_and_not_tried_again(env, clock):
    from padpp.services import build_services
    from padpp.settings import Settings

    services = build_services(Settings.from_env(env | {"PADPP_JOB_SECONDS": "1"}), clock=clock)

    class Slow:
        calls = 0

        def process(self, document_id):
            Slow.calls += 1
            time.sleep(30)

    document_id = upload(services, make("bill_bescom", 1))
    started = time.monotonic()
    assert Worker(services, pipeline=Slow()).run_once() is True
    assert time.monotonic() - started < 10
    assert state(services, document_id) == "failed"
    assert services.documents.error(document_id) == "timed_out"
    clock.add(days=1)
    assert Worker(services, pipeline=Slow()).run_once() is False and Slow.calls == 1


def test_rerunning_a_job_replaces_its_old_result(services, clock):
    sample = make("bill_bescom", 1)
    document_id = upload(services, sample)
    Worker(services).run_once()
    with closing(services.db.connect()) as conn, conn:
        conn.execute("UPDATE jobs SET state = 'queued' WHERE document_id = ?", (document_id,))
    Worker(services).run_once()
    with closing(services.db.connect()) as conn:
        (count,) = conn.execute(
            "SELECT count(*) FROM results WHERE document_id = ?", (document_id,)
        ).fetchone()
    assert count == 1


def test_what_the_worker_logs_names_no_value(services, capsys):
    upload(services, make("bill_bescom", 1), name="Murugan Selvaraj.pdf")
    Worker(services, pipeline=Broken()).run_once()
    err = capsys.readouterr().err
    assert '"step_failed"' in err and '"rules"' in err
    assert "Murugan" not in err and "Selvaraj" not in err


def test_the_models_load_when_the_worker_starts_not_inside_the_first_job(
    env, clock, fake_finder, monkeypatch
):
    """The first job's time limit must not include loading seven gigabytes of models."""
    import os

    from padpp import worker as worker_module
    from padpp.services import build_services
    from padpp.settings import Settings

    services = build_services(Settings.from_env(env | {"PADPP_JOB_SECONDS": "1"}), clock=clock)
    loaded = []

    def slow_loader():
        if not loaded:
            time.sleep(1.5)  # longer than the job's whole limit
            loaded.append(time.monotonic())
        return fake_finder

    services.get_finder = slow_loader
    document_id = upload(services, make("bill_bescom", 1))

    # One turn of the loop: the parent is still there for the first check, then gone.
    parent = os.getppid()
    parents = iter([parent])
    monkeypatch.setattr(worker_module.os, "getppid", lambda: next(parents, -1))
    Worker(services).run_forever(parent=parent)

    assert loaded, "the worker did not load the finder"
    assert state(services, document_id) == "completed"


def test_a_finder_that_cannot_load_does_not_stop_the_worker_starting(services, monkeypatch):
    import os

    from padpp import worker as worker_module

    def broken():
        raise OSError("the model folder said Murugan Selvaraj")

    services.get_finder = broken
    parent = os.getppid()
    monkeypatch.setattr(worker_module.os, "getppid", lambda: -1)  # the parent is gone at once
    Worker(services).run_forever(parent=parent)  # returns: no exception
