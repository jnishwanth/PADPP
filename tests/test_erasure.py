"""Erasing one document, and everyone linked by an ID."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from padpp.api.app import create_app
from padpp.api.uploads import accept
from padpp.models import Kind
from padpp.privacy.crypto import KeyGone
from padpp.privacy.fingerprints import fingerprint
from padpp.storage.retention import erase_by_id, erase_document
from padpp.worker import Worker
from synthetic.generate import make
from tests.helpers import assert_no_pii, digital, readable_text, redraw

AUDIT = ("access_log", "llm_calls")


def process(services, sample, name="a.pdf"):
    document_id = accept(services, sample.data, name).document_id
    Worker(services).run_once()
    return document_id


def tables_holding(services, document_id):
    with closing(sqlite3.connect(services.db.path)) as conn:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return [
            t
            for t in names
            if t not in AUDIT
            and not t.startswith("sqlite_")
            and any(document_id in row for row in conn.execute(f"SELECT * FROM '{t}'"))
        ]


def everything_on_disk(services) -> bytes:
    folder = services.settings.data_folder
    return b"".join(p.read_bytes() for p in folder.rglob("*") if p.is_file())


def shared_number_bills():
    """Two bills for the same consumer number, and a third for someone else."""
    first = make("bill_bescom", 1)
    number = first.truth.fields["consumer_number"]
    other_number = digital("bill_bescom", 2).truth.fields["consumer_number"]
    second = redraw("bill_bescom", 2, {other_number: number})
    return first, second, make("bill_bescom", 3), number


# ---- Processing keeps a fingerprint of each linkable ID ----


def test_a_processed_bill_keeps_a_fingerprint_of_its_consumer_number_and_not_the_number(services):
    sample = make("bill_bescom", 1)
    document_id = process(services, sample)
    number = sample.truth.fields["consumer_number"]
    key = services.settings.fingerprint_key
    with closing(services.db.connect()) as conn:
        rows = conn.execute(
            "SELECT kind, fingerprint FROM fingerprints WHERE document_id = ?", (document_id,)
        ).fetchall()
    assert ("CONSUMER_NO", fingerprint(key, Kind.CONSUMER_NO, number)) in rows
    assert number.encode() not in everything_on_disk(services)


def test_processing_again_does_not_pile_up_fingerprints(services):
    from padpp.pipeline import Pipeline

    document_id = process(services, make("bill_bescom", 1))
    with closing(services.db.connect()) as conn:
        before = conn.execute("SELECT count(*) FROM fingerprints").fetchone()[0]
    Pipeline(services).process(document_id)
    with closing(services.db.connect()) as conn:
        assert conn.execute("SELECT count(*) FROM fingerprints").fetchone()[0] == before


# ---- One document ----


def test_nothing_survives_erasure(services):
    sample = make("bill_bescom", 1)
    document_id = process(services, sample)
    sealed = services.files._path(document_id).read_bytes()
    sealed_vault = None
    with closing(services.db.connect()) as conn:
        (sealed_vault,) = conn.execute(
            "SELECT sealed_value FROM vault WHERE document_id = ? LIMIT 1", (document_id,)
        ).fetchone()
        (wrapped,) = conn.execute(
            "SELECT wrapped_key FROM document_keys WHERE document_id = ?", (document_id,)
        ).fetchone()

    assert erase_document(services, document_id) is True

    assert not services.files._path(document_id).exists()
    on_disk = everything_on_disk(services)
    for trace in (sealed, sealed_vault, wrapped):
        assert trace not in on_disk
    assert tables_holding(services, document_id) == []
    with pytest.raises(KeyGone):
        services.keys.get(document_id)
    assert services.documents.status(document_id) is None
    assert_no_pii(readable_text(on_disk), sample.truth)


def test_erasing_a_document_that_is_not_there_says_so_and_touches_nothing_else(services):
    kept = process(services, make("bill_bescom", 1))
    assert erase_document(services, "nope") is False
    assert services.documents.status(kept) == "completed"
    assert services.vault.load(kept)


def test_the_same_file_uploaded_after_erasure_is_a_new_document(services):
    sample = make("bill_bescom", 1)
    document_id = process(services, sample)
    erase_document(services, document_id)
    assert accept(services, sample.data, "a.pdf").document_id != document_id


def test_erasure_is_written_in_the_audit_log_by_id_only(services):
    document_id = process(services, make("bill_bescom", 1))
    erase_document(services, document_id)
    assert services.documents.access_log(document_id) == [("erase", "admin")]


# ---- Everyone linked ----


def test_one_id_erases_every_linked_document(services):
    first, second, other, number = shared_number_bills()
    a, b, c = (process(services, s) for s in (first, second, other))

    # Written another way: the spaces and the case mean nothing.
    spaced = " ".join(number) if number.isdigit() else number.lower()
    assert erase_by_id(services, Kind.CONSUMER_NO, spaced) == 2

    assert services.documents.status(a) is None and services.documents.status(b) is None
    assert services.documents.status(c) == "completed"
    assert services.vault.load(c)
    assert tables_holding(services, a) == tables_holding(services, b) == []


def test_an_id_nobody_has_erases_nothing(services):
    process(services, make("bill_bescom", 1))
    assert erase_by_id(services, Kind.CONSUMER_NO, "000000000000") == 0


@pytest.mark.parametrize("kind", ["FILE", Kind.PERSON, Kind.ADDRESS, "nonsense"])
def test_only_linkable_kinds_can_be_asked_for(services, kind):
    process(services, make("bill_bescom", 1))
    with pytest.raises(ValueError):
        erase_by_id(services, kind, "x")


# ---- The routes ----


@pytest.fixture
def client(services):
    return TestClient(create_app(services), raise_server_exceptions=False)


def headers(env, role):
    return {"X-API-Key": env[f"PADPP_{role.upper()}_KEY"]}


def test_viewer_cannot_erase(client, env, services):
    document_id = process(services, make("bill_bescom", 1))
    for role in ("viewer", "privileged"):
        reply = client.delete(f"/documents/{document_id}", headers=headers(env, role))
        assert (reply.status_code, reply.json()) == (403, {"error": "forbidden"})
    reply = client.post(
        "/erasure-requests", json={"kind": "PAN", "value": "x"}, headers=headers(env, "viewer")
    )
    assert reply.status_code == 403
    assert services.documents.status(document_id) == "completed"
    assert client.delete(f"/documents/{document_id}").status_code == 401


def test_an_admin_erases_a_document(client, env, services):
    document_id = process(services, make("bill_bescom", 1))
    reply = client.delete(f"/documents/{document_id}", headers=headers(env, "admin"))
    assert (reply.status_code, reply.json()) == (200, {"erased": 1})
    for rehydrate in ("", "?rehydrate=true"):
        got = client.get(f"/documents/{document_id}{rehydrate}", headers=headers(env, "privileged"))
        assert (got.status_code, got.json()) == (404, {"error": "not_found"})
    again = client.delete(f"/documents/{document_id}", headers=headers(env, "admin"))
    assert (again.status_code, again.json()) == (404, {"error": "not_found"})


def test_an_admin_erases_by_id_in_the_body(client, env, services):
    first, second, other, number = shared_number_bills()
    *_, c = (process(services, s) for s in (first, second, other))
    reply = client.post(
        "/erasure-requests",
        json={"kind": "CONSUMER_NO", "value": number},
        headers=headers(env, "admin"),
    )
    assert (reply.status_code, reply.json()) == (200, {"erased": 2})
    assert services.documents.status(c) == "completed"


@pytest.mark.parametrize(
    "body",
    [{"kind": "PERSON", "value": "x"}, {"kind": "FILE", "value": "x"}, {"kind": "PAN"}, {}, []],
)
def test_a_bad_erasure_request_is_refused_without_repeating_it(client, env, body):
    reply = client.post("/erasure-requests", json=body, headers=headers(env, "admin"))
    assert (reply.status_code, reply.json()) == (422, {"error": "invalid_request"})


def test_no_value_reaches_a_log_line(client, env, services, capfd):
    capfd.readouterr()
    client.post(
        "/erasure-requests",
        json={"kind": "PAN", "value": "ABCDE1234F"},
        headers=headers(env, "admin"),
    )
    seen = capfd.readouterr()
    assert "ABCDE1234F" not in seen.out + seen.err


# ---- A crash half way ----


@pytest.mark.parametrize("step", [("vault", "delete"), ("documents", "forget")])
def test_a_crash_during_erasure_never_leaves_a_live_key_and_a_retry_finishes(
    services, monkeypatch, step
):
    sample = make("bill_bescom", 1)
    document_id = process(services, sample)
    owner, method = step

    def crash(*_args):
        raise RuntimeError("the machine went down")

    monkeypatch.setattr(getattr(services, owner), method, crash)
    with pytest.raises(RuntimeError):
        erase_document(services, document_id)
    with pytest.raises(KeyGone):  # nothing sealed can be opened, whatever else is left
        services.keys.get(document_id)

    monkeypatch.undo()
    assert erase_document(services, document_id) is True  # the document is still findable
    assert tables_holding(services, document_id) == []
    assert_no_pii(readable_text(everything_on_disk(services)), sample.truth)


# ---- An erasure that lands while the worker is still processing ----


def _erased_mid_processing(services):
    from padpp.pipeline import Pipeline

    document_id = accept(services, make("bill_bescom", 1).data, "a.pdf").document_id
    result = Pipeline(services).process(document_id)  # the worker is part way through
    erase_document(services, document_id)  # ... and the erasure lands
    return document_id, result


def test_a_result_that_arrives_after_the_erasure_is_not_kept(services):
    document_id, result = _erased_mid_processing(services)
    services.documents.finish(document_id, result.to_json(private=True), "EB_BILL", "CONFIDENTIAL")
    assert tables_holding(services, document_id) == []
    assert services.documents.load_result(document_id) is None


def test_fingerprints_that_arrive_after_the_erasure_are_not_kept(services):
    document_id, _ = _erased_mid_processing(services)
    services.documents.set_id_fingerprints(document_id, [("CONSUMER_NO", "f" * 64)])
    assert tables_holding(services, document_id) == []


def test_a_result_for_a_document_still_there_is_saved(services):
    document_id = process(services, make("bill_bescom", 1))
    assert services.documents.load_result(document_id) is not None
    with closing(services.db.connect()) as conn:
        assert conn.execute("SELECT count(*) FROM fingerprints WHERE kind != 'FILE'").fetchone()[0]
