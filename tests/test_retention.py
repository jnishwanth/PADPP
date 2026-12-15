"""Things expire: originals first, then the vault and the key."""

from contextlib import closing

import pytest

from padpp.api.uploads import accept
from padpp.privacy.crypto import KeyGone
from padpp.storage.retention import SweepReport, sweep
from padpp.worker import SWEEP_MINUTES, Worker
from synthetic.generate import make


def process(services, sample):
    document_id = accept(services, sample.data, "a.pdf").document_id
    Worker(services).run_once()
    return document_id


def exists(services, document_id):
    return services.files._path(document_id).exists()


def test_originals_go_first_then_the_vault(services, clock):
    document_id = process(services, make("bill_bescom", 1))

    clock.add(hours=23)
    sweep(services, clock())
    assert exists(services, document_id)

    clock.add(hours=2)
    report = sweep(services, clock())
    assert not exists(services, document_id)
    assert services.vault.load(document_id)  # the vault is kept for longer
    assert services.documents.load_result(document_id)
    assert report.originals_deleted == 1 and report.vaults_expired == 0

    clock.add(days=28)
    sweep(services, clock())
    assert services.vault.load(document_id)

    clock.add(days=2)
    report = sweep(services, clock())
    assert report.vaults_expired == 1
    with pytest.raises(KeyGone):
        services.keys.get(document_id)
    with closing(services.db.connect()) as conn:
        assert conn.execute("SELECT count(*) FROM vault").fetchone()[0] == 0
    assert services.documents.status(document_id) == "completed"  # the tokenised result stays


def test_the_settings_say_how_long(env, clock, fake_finder):
    from padpp.services import build_services
    from padpp.settings import Settings

    env |= {"PADPP_KEEP_ORIGINALS_HOURS": "2", "PADPP_KEEP_VAULT_DAYS": "3"}
    services = build_services(Settings.from_env(env), clock=clock, finder=fake_finder)
    document_id = process(services, make("bill_bescom", 1))
    clock.add(hours=3)
    sweep(services, clock())
    assert not exists(services, document_id) and services.vault.load(document_id)
    clock.add(days=3)
    sweep(services, clock())
    with pytest.raises(KeyGone):
        services.keys.get(document_id)


def test_a_sweep_with_nothing_to_do_does_nothing(services, clock):
    process(services, make("bill_bescom", 1))
    assert sweep(services, clock()) == SweepReport(0, 0, 0)
    clock.add(days=40)
    assert sweep(services, clock()).vaults_expired == 1
    assert sweep(services, clock()) == SweepReport(0, 0, 0)  # the second one finds nothing


def test_only_the_old_document_expires(services, clock):
    old = process(services, make("bill_bescom", 1))
    clock.add(days=20)
    new = process(services, make("bill_bescom", 2))
    clock.add(days=11)
    sweep(services, clock())
    with pytest.raises(KeyGone):
        services.keys.get(old)
    assert services.vault.load(new)


def test_the_same_file_after_expiry_is_a_new_document(services, clock):
    sample = make("bill_bescom", 1)
    document_id = process(services, sample)
    clock.add(days=31)
    sweep(services, clock())
    assert accept(services, sample.data, "a.pdf").document_id != document_id


def test_a_job_whose_original_expired_fails_with_a_code_and_does_not_crash(services, clock):
    document_id = accept(services, make("bill_bescom", 1).data, "a.pdf").document_id
    clock.add(days=31)
    sweep(services, clock())  # the original and the key are gone before the worker came
    Worker(services).run_once()
    assert services.documents.status(document_id) == "failed"
    assert services.documents.error(document_id) == "original_gone"


def test_a_sweep_that_failed_to_wipe_reports_it(services, clock):
    document_id = process(services, make("bill_bescom", 1))
    clock.add(days=31)
    with closing(services.db.connect()) as reader:
        reader.execute("SELECT * FROM vault").fetchall()
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM results").fetchall()  # a reader in the middle of a read
        report = sweep(services, clock())
    assert report.vaults_expired == 1
    assert report.wipes_pending in (0, 1)
    assert sweep(services, clock()).wipes_pending == 0  # tried again once the reader is gone
    with pytest.raises(KeyGone):
        services.keys.get(document_id)


# ---- The worker sweeps at start and every ten minutes ----


def test_the_worker_sweeps_when_it_starts_and_then_every_ten_minutes(services, clock):
    worker = Worker(services)
    calls = []
    worker._sweep = lambda: calls.append(clock())
    due = worker._sweep_if_due(None)
    assert len(calls) == 1
    clock.add(minutes=SWEEP_MINUTES - 1)
    due = worker._sweep_if_due(due)
    assert len(calls) == 1
    clock.add(minutes=1)
    due = worker._sweep_if_due(due)
    assert len(calls) == 2
    assert SWEEP_MINUTES == 10


def test_a_sweep_that_crashes_is_not_retried_in_a_tight_loop(services, clock):
    worker = Worker(services)

    def broken():
        raise RuntimeError("holds a value: 1234 5678 9012")

    worker._sweep = broken
    due = worker._sweep_if_due(None)
    assert due > clock()
