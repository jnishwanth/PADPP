import json
import tempfile

import pytest
from fastapi.testclient import TestClient

from padpp.api.app import create_app
from padpp.worker import Worker
from synthetic.generate import make
from tests.helpers import assert_no_pii, pdf_of

VIEWER, PRIVILEGED, ADMIN = "viewer", "privileged", "admin"


@pytest.fixture
def client(services):
    return TestClient(create_app(services), raise_server_exceptions=False)


@pytest.fixture
def worker(services):
    return Worker(services)


@pytest.fixture
def key(env):
    keys = {
        VIEWER: env["PADPP_VIEWER_KEY"],
        PRIVILEGED: env["PADPP_PRIVILEGED_KEY"],
        ADMIN: env["PADPP_ADMIN_KEY"],
    }
    return lambda role: {"X-API-Key": keys[role]} if role else {}


def upload(client, key, sample, name="Murugan bill.pdf", role=VIEWER):
    return client.post("/documents", files={"file": (name, sample.data)}, headers=key(role))


def test_upload_process_and_read(client, worker, key):
    s = make("bill_bescom", 1)
    r = upload(client, key, s)
    assert r.status_code == 202
    assert set(r.json()) == {"document_id", "status"} and r.json()["status"] == "queued"
    worker.run_once()
    body = client.get(f"/documents/{r.json()['document_id']}", headers=key(VIEWER)).json()
    assert body["status"] == "completed" and body["sensitivity_level"] == "CONFIDENTIAL"
    assert body["extracted_fields"]["consumer_name"]["value"] == "<PERSON_1>"
    assert_no_pii(json.dumps(body), s.truth)


def test_a_queued_document_has_a_status_and_nothing_else(client, key):
    document_id = upload(client, key, make("bill_bescom", 1)).json()["document_id"]
    body = client.get(f"/documents/{document_id}", headers=key(VIEWER)).json()
    assert body == {"document_id": document_id, "status": "queued"}


def test_only_privileged_users_see_real_values(client, worker, key, services):
    s = make("bill_bescom", 1)
    document_id = upload(client, key, s).json()["document_id"]
    worker.run_once()
    url = f"/documents/{document_id}?rehydrate=true"
    refused = client.get(url, headers=key(VIEWER))
    assert refused.status_code == 403 and refused.json() == {"error": "forbidden"}
    for role in (PRIVILEGED, ADMIN):
        body = client.get(url, headers=key(role)).json()
        assert body["extracted_fields"]["consumer_name"]["value"] == s.truth.fields["consumer_name"]
        assert "token" not in body["extracted_fields"]["consumer_name"]
    assert services.documents.access_log(document_id) == [
        ("rehydrate", "privileged"),
        ("rehydrate", "admin"),
    ]


def test_a_refused_rehydrate_is_not_logged_as_a_use(client, worker, key, services, capsys):
    document_id = upload(client, key, make("bill_bescom", 1)).json()["document_id"]
    worker.run_once()
    client.get(f"/documents/{document_id}?rehydrate=true", headers=key(VIEWER))
    client.get(f"/documents/{document_id}?rehydrate=true")
    assert services.documents.access_log(document_id) == []
    assert '"rehydrate"' not in capsys.readouterr().err


def test_a_granted_rehydrate_is_logged_without_the_values(client, worker, key, capsys):
    s = make("bill_bescom", 1)
    document_id = upload(client, key, s).json()["document_id"]
    worker.run_once()
    capsys.readouterr()
    client.get(f"/documents/{document_id}?rehydrate=true", headers=key(PRIVILEGED))
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines()]
    [use] = [x for x in lines if x["event"] == "rehydrate"]
    assert (use["document_id"], use["role"]) == (document_id, "privileged")
    assert_no_pii(json.dumps(lines), s.truth)


def test_same_file_twice_is_one_document(client, key):
    s = make("bill_bescom", 1)
    first = upload(client, key, s)
    second = upload(client, key, s, name="another name.pdf")
    assert second.status_code in (200, 202)
    assert first.json()["document_id"] == second.json()["document_id"]
    other = upload(client, key, make("bill_bescom", 2))
    assert other.json()["document_id"] != first.json()["document_id"]


def test_the_file_name_is_not_kept_in_plain(client, key, services):
    name = "Murugan Selvaraj bill.pdf"
    document_id = upload(client, key, make("bill_bescom", 1), name=name).json()["document_id"]
    _stored, original_name = services.files.load(document_id)
    assert original_name == name  # sealed with the document
    for path in services.settings.data_folder.rglob("*"):
        if path.is_file():
            assert b"Murugan" not in path.read_bytes()


def test_large_upload_never_touches_disk(client, key, monkeypatch):
    def forbidden(self):
        raise AssertionError("an upload went to a temporary file")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", forbidden)
    big = pdf_of("Minutes of the annual sports day") + b"\n%" + b"x" * 5_000_000
    reply = client.post("/documents", files={"file": ("big.pdf", big)}, headers=key(VIEWER))
    assert reply.status_code == 202 and reply.json()["document_id"]


def test_a_file_over_the_limit_is_refused_before_it_is_kept(client, key, services):
    big = b"%PDF-1.4\n" + b"x" * (20 * 1024 * 1024)
    reply = client.post("/documents", files={"file": ("big.pdf", big)}, headers=key(VIEWER))
    assert reply.status_code == 413 and reply.json() == {"error": "too_large"}
    assert not list(services.settings.data_folder.rglob("*.bin"))


@pytest.mark.parametrize(
    "data,status,code",
    [
        (b"", 400, "empty_document"),
        (b"\x00\x01\x02 not any kind of document", 415, "unsupported_type"),
    ],
)
def test_a_file_that_is_nothing_we_read_is_refused_by_its_content(client, key, data, status, code):
    reply = client.post("/documents", files={"file": ("x.pdf", data)}, headers=key(VIEWER))
    assert (reply.status_code, reply.json()) == (status, {"error": code})


def test_an_upload_with_no_file_part_is_refused(client, key):
    reply = client.post("/documents", data={"note": "hello"}, headers=key(VIEWER))
    assert reply.status_code in (400, 422) and set(reply.json()) == {"error"}


def test_a_name_that_is_not_a_document_is_not_found(client, key):
    for path in ("/documents/no-such-document", "/documents/../etc", "/documents/" + "a" * 500):
        reply = client.get(path, headers=key(VIEWER))
        assert reply.status_code == 404 and set(reply.json()) == {"error"}


def test_keys_and_roles(client, key):
    sample = make("bill_bescom", 1)
    assert upload(client, key, sample, role=None).status_code == 401
    bad = client.post(
        "/documents", files={"file": ("a.pdf", sample.data)}, headers={"X-API-Key": "no"}
    )
    assert bad.status_code == 401 and bad.json() == {"error": "invalid_key"}
    assert client.get("/documents/x", headers=key(None)).json() == {"error": "missing_key"}
    for role in (VIEWER, PRIVILEGED, ADMIN):  # a higher role may do what a lower one may
        assert client.get("/documents/x", headers=key(role)).status_code == 404


def test_health_needs_no_key(client):
    reply = client.get("/health")
    assert reply.status_code == 200 and reply.json() == {"status": "ok"}


def test_an_error_reply_never_echoes_the_input(client, key):
    reply = client.post(
        "/documents",
        content=b"Murugan Selvaraj",
        headers=key(VIEWER) | {"content-type": "multipart/form-data"},
    )
    assert reply.status_code in (400, 422) and "Murugan" not in reply.text
    assert set(reply.json()) == {"error"}
    reply = client.get("/documents/x?rehydrate=Murugan", headers=key(PRIVILEGED))
    assert reply.status_code == 422 and "Murugan" not in reply.text
    assert reply.json() == {"error": "invalid_request"}


def test_an_unexpected_crash_is_an_error_code_and_a_log_line_without_the_message(
    client, key, monkeypatch, capsys
):
    def boom(*args):
        raise ValueError("Murugan Selvaraj")

    monkeypatch.setattr("padpp.api.app.load_document", boom)
    reply = client.get("/documents/abc", headers=key(VIEWER))
    assert (reply.status_code, reply.json()) == (500, {"error": "internal_error"})
    err = capsys.readouterr().err
    assert "Murugan" not in err and "ValueError" in err
    assert all(json.loads(line) for line in err.splitlines())


def test_every_request_is_logged_without_the_document_id_in_the_route(client, key, capsys):
    client.get("/documents/some-id", headers=key(VIEWER))
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines()]
    [line] = [x for x in lines if x["event"] == "request"]
    assert line["route"] == "/documents/{document_id}" and line["method"] == "GET"
    assert line["status_code"] == 404 and line["role"] == "viewer"


def test_a_failed_document_shows_its_error_code(client, worker, key):
    s = make("bill_bescom", 1)
    document_id = upload(client, key, type(s)(s.name, s.data[:2000], s.truth)).json()["document_id"]
    worker.run_once()
    body = client.get(f"/documents/{document_id}", headers=key(VIEWER)).json()
    assert body == {"document_id": document_id, "status": "failed", "error": "damaged_file"}


def test_the_entry_one_documents_key_cannot_open_anothers_vault(client, worker, key, services):
    from contextlib import closing

    first, second = make("bill_bescom", 1), make("bill_bescom", 2)
    first_id = upload(client, key, first).json()["document_id"]
    second_id = upload(client, key, second).json()["document_id"]
    worker.run_once()
    worker.run_once()
    with closing(services.db.connect()) as conn, conn:
        conn.execute("DELETE FROM vault WHERE document_id = ?", (first_id,))
        conn.execute(
            "UPDATE vault SET document_id = ? WHERE document_id = ?", (first_id, second_id)
        )
    reply = client.get(f"/documents/{first_id}?rehydrate=true", headers=key(PRIVILEGED))
    assert reply.status_code >= 400 and set(reply.json()) == {"error"}
    assert_no_pii(reply.text, second.truth)
    assert services.documents.access_log(first_id) == []


def test_a_web_page_is_accepted_and_read(client, worker, key):
    page = b"<!DOCTYPE html><html><body><h1>NOTIFICATION</h1><p>Subject: Fee revision</p></body></html>"
    reply = client.post("/documents", files={"file": ("notice.html", page)}, headers=key(VIEWER))
    assert reply.status_code == 202
    worker.run_once()
    body = client.get(f"/documents/{reply.json()['document_id']}", headers=key(VIEWER)).json()
    assert body["status"] == "completed"


def test_a_tiff_is_accepted_by_its_content(client, key):
    import io

    from PIL import Image

    file = io.BytesIO()
    first, second = Image.new("L", (60, 80), 255), Image.new("L", (60, 80), 0)
    first.save(file, "TIFF", save_all=True, append_images=[second])
    reply = client.post(
        "/documents", files={"file": ("scan.tif", file.getvalue())}, headers=key(VIEWER)
    )
    assert reply.status_code == 202 and reply.json()["status"] == "queued"
