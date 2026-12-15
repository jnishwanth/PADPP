import pytest
from fastapi.testclient import TestClient

from padpp.api.app import create_app
from padpp.storage.retention import sweep
from padpp.worker import Worker
from synthetic.generate import make
from tests.helpers import assert_no_pii, pdf_of


@pytest.fixture
def client(services):
    return TestClient(create_app(services), raise_server_exceptions=False)


def upload(client, env, data, name="a.pdf"):
    key = {"X-API-Key": env["PADPP_VIEWER_KEY"]}
    return client.post("/documents", files={"file": (name, data)}, headers=key).json()[
        "document_id"
    ]


def numbers(text):
    """Each metric line as {name with labels: value}."""
    return {
        line.rsplit(" ", 1)[0]: float(line.rsplit(" ", 1)[1])
        for line in text.splitlines()
        if line and not line.startswith("#")
    }


def test_metrics_need_no_key_and_start_at_zero(client):
    reply = client.get("/metrics")
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("text/plain")
    counts = numbers(reply.text)
    assert counts['padpp_documents_total{status="completed"}'] == 0
    assert counts['padpp_documents_total{status="failed"}'] == 0
    assert counts["padpp_llm_calls_total"] == 0
    assert counts["padpp_redactions_total"] == 0


def test_documents_and_redactions_are_counted(client, env, services):
    bill = make("bill_bescom", 1)
    upload(client, env, bill.data)
    upload(client, env, make("bill_bescom", 2).data)
    worker = Worker(services)
    worker.run_once()
    worker.run_once()
    text = client.get("/metrics").text
    counts = numbers(text)
    assert counts['padpp_documents_total{status="completed"}'] == 2
    assert counts["padpp_redactions_total"] > 0
    assert_no_pii(text, bill.truth)


def test_a_failure_is_counted(client, env, services):
    upload(client, env, pdf_of("x")[:20] + b"damaged", "damaged.pdf")
    Worker(services).run_once()
    counts = numbers(client.get("/metrics").text)
    assert counts['padpp_documents_total{status="failed"}'] == 1
    assert counts['padpp_documents_total{status="completed"}'] == 0


def test_a_crash_that_gives_up_is_counted_once(client, env, services, clock):
    class Broken:
        def process(self, document_id):
            from padpp.pipeline import StepFailed

            raise StepFailed("rules", "ValueError")

    upload(client, env, make("bill_bescom", 1).data)
    worker = Worker(services, Broken())
    for _ in range(5):
        worker.run_once()
        clock.add(minutes=10)
    assert numbers(client.get("/metrics").text)['padpp_documents_total{status="failed"}'] == 1


def test_llm_calls_are_counted_from_the_call_log(client, services):
    """Only calls that reached an LLM count. A blocked call is in the log too, with no prompt
    hash, because nothing was sent."""
    from padpp.gateway.audit import Audit, Call

    audit = Audit(services.db, services.clock)
    sent = Call("d", "m", "external", "confidential_cleaned_text", "ab" * 32, 1, 1, 0, "ok")
    audit.record(sent)
    audit.record(
        Call("d", "m", "external", "confidential_cleaned_text", None, 0, 0, 0, "blocked_scan")
    )
    assert numbers(client.get("/metrics").text)["padpp_llm_calls_total"] == 1


def test_counts_survive_erasure_and_expiry(client, env, services, clock):
    upload(client, env, make("bill_bescom", 1).data)
    Worker(services).run_once()
    clock.add(days=31)
    sweep(services, clock())
    assert numbers(client.get("/metrics").text)['padpp_documents_total{status="completed"}'] == 1


def test_rehydrating_after_the_vault_expired_says_so(client, env, services, clock):
    document_id = upload(client, env, make("bill_bescom", 1).data)
    Worker(services).run_once()
    clock.add(days=31)
    sweep(services, clock())
    keys = {"X-API-Key": env["PADPP_PRIVILEGED_KEY"]}
    reply = client.get(f"/documents/{document_id}?rehydrate=true", headers=keys)
    assert (reply.status_code, reply.json()) == (410, {"error": "expired"})
    plain = client.get(f"/documents/{document_id}", headers={"X-API-Key": env["PADPP_VIEWER_KEY"]})
    assert plain.status_code == 200 and plain.json()["status"] == "completed"
