"""A spreadsheet's personal columns follow config/redaction.yaml and reach the vault, as a bill's
and a deed's fields do: a token, a mask or nothing in the output, the original kept sealed in the
document's vault for a privileged user (`?rehydrate=true`)."""

import csv
import io
import time
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from padpp.api.app import create_app
from padpp.api.uploads import accept
from padpp.models import Kind
from padpp.privacy.crypto import KeyGone
from padpp.services import build_services
from padpp.settings import Settings
from padpp.storage.retention import erase_document
from padpp.worker import Worker
from synthetic.common import Truth
from tests.helpers import assert_no_pii, storage_text

LEVELS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED")
NAMES = ["Ravi Kumar", "Asha Devi Rao", "Ravi Kumar"]
AADHAARS = ["4821 7736 1094", "9201 4455 3380", "4821 7736 1094"]
MOBILES = ["98450 12345", "70123 45678", "98450 12345"]
NOTES = ["Meter replaced in June", "Bill handed over", "Paid in full"]
HEADINGS = ["Customer Name", "Aadhaar", "Mobile", "Notes"]
SECRETS = Truth(
    "STRUCTURED_DATA",
    {},
    pii=[
        ("PERSON", "Ravi Kumar"),
        ("PERSON", "Asha Devi Rao"),
        ("AADHAAR", "4821 7736 1094"),
        ("AADHAAR", "9201 4455 3380"),
        ("PHONE", "98450 12345"),
        ("PHONE", "70123 45678"),
    ],
    lookalikes=[],
)


def sheet(names=NAMES, aadhaars=AADHAARS, mobiles=MOBILES, notes=NOTES) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADINGS)
    writer.writerows(zip(names, aadhaars, mobiles, notes, strict=True))
    return out.getvalue().encode()


def rebuilt(env, clock, fake_finder, rules: dict[str, dict] | None = None):
    """The service, started again after config/redaction.yaml was changed: `rules` maps a kind
    to the rule it gets at every level."""
    if rules:
        path = Path(env["PADPP_CONFIG_FOLDER"]) / "redaction.yaml"
        config = yaml.safe_load(path.read_text("utf-8"))
        for kind, how in rules.items():
            for level in LEVELS:
                config[kind][level].update(how)
        path.write_text(yaml.safe_dump(config), "utf-8")
    return build_services(
        Settings.from_env(env), clock=clock, sleep=lambda _s: None, finder=fake_finder
    )


def process(services, data: bytes) -> str:
    document_id = accept(services, data, "customers.csv").document_id
    assert Worker(services).run_once()
    assert services.documents.status(document_id) == "completed"
    return document_id


def headers(env, role):
    return {"X-API-Key": env[f"PADPP_{role.upper()}_KEY"]}


def cells(body: dict, heading: str) -> list:
    columns = [c["name"] for c in body["extracted_fields"]["columns"]["value"]]
    return [row[columns.index(heading)] for row in body["extracted_fields"]["rows"]["value"]]


@pytest.fixture
def client(services):
    return TestClient(create_app(services), raise_server_exceptions=False)


def read(client, env, document_id, role="viewer", rehydrate=False):
    url = f"/documents/{document_id}" + ("?rehydrate=true" if rehydrate else "")
    return client.get(url, headers=headers(env, role))


# ---- The output follows redaction.yaml ----


def test_personal_cells_are_tokens_or_masks_as_redaction_yaml_says(client, env, services):
    document_id = process(services, sheet())
    body = read(client, env, document_id).json()
    # A name is a token, and the same person is the same token in every cell.
    assert cells(body, "Customer Name") == ["<PERSON_1>", "<PERSON_2>", "<PERSON_1>"]
    assert cells(body, "Aadhaar") == ["XXXX-XXXX-1094", "XXXX-XXXX-3380", "XXXX-XXXX-1094"]
    assert cells(body, "Mobile") == ["XXXXXX2345", "XXXXXX5678", "XXXXXX2345"]
    assert cells(body, "Notes") == NOTES  # free text: the finder's findings only
    assert_no_pii(str(body), SECRETS)


@pytest.mark.parametrize(
    ("rules", "heading", "want"),
    [
        ({"PHONE": {"output": "token"}}, "Mobile", ["<PHONE_1>", "<PHONE_2>", "<PHONE_1>"]),
        ({"PHONE": {"output": "remove"}}, "Mobile", [None, None, None]),
        ({"PERSON": {"output": "mask"}}, "Customer Name", ["XXXX", "XXXX", "XXXX"]),
        ({"PERSON": {"output": "remove"}}, "Customer Name", [None, None, None]),
        (
            {"AADHAAR": {"output": "token"}},
            "Aadhaar",
            ["<AADHAAR_1>", "<AADHAAR_2>", "<AADHAAR_1>"],
        ),
    ],
)
def test_changing_redaction_yaml_changes_the_cells(env, clock, fake_finder, rules, heading, want):
    services = rebuilt(env, clock, fake_finder, rules)
    client = TestClient(create_app(services), raise_server_exceptions=False)
    document_id = process(services, sheet())
    body = read(client, env, document_id).json()
    assert cells(body, heading) == want
    assert_no_pii(str(body), SECRETS)


def test_an_empty_cell_stays_empty(client, env, services):
    data = sheet(mobiles=["98450 12345", "", "98450 12345"])
    body = read(client, env, process(services, data)).json()
    assert cells(body, "Mobile") == ["XXXXXX2345", None, "XXXXXX2345"]


# ---- The vault, and rehydrate ----


def test_a_privileged_user_gets_the_original_cells_and_a_viewer_does_not(client, env, services):
    document_id = process(services, sheet())
    restored = read(client, env, document_id, "privileged", rehydrate=True)
    assert restored.status_code == 200
    body = restored.json()
    assert cells(body, "Customer Name") == NAMES
    assert cells(body, "Mobile") == MOBILES
    # The vault keeps only the last four digits of an Aadhaar, so that is all that comes back.
    assert cells(body, "Aadhaar") == ["XXXX-XXXX-1094", "XXXX-XXXX-3380", "XXXX-XXXX-1094"]
    assert cells(body, "Notes") == NOTES

    refused = read(client, env, document_id, "viewer", rehydrate=True)
    assert refused.status_code == 403
    assert_no_pii(refused.text, SECRETS)
    plain = read(client, env, document_id, "viewer")
    assert cells(plain.json(), "Customer Name") == ["<PERSON_1>", "<PERSON_2>", "<PERSON_1>"]
    # The tokens behind the cells are private: a viewer is not sent them.
    assert set(plain.json()["extracted_fields"]["rows"]) == {
        "value",
        "confidence",
        "source",
        "needs_review",
    }


def test_a_cell_the_output_removed_is_still_restored(env, clock, fake_finder):
    services = rebuilt(env, clock, fake_finder, {"PHONE": {"output": "remove"}})
    client = TestClient(create_app(services), raise_server_exceptions=False)
    document_id = process(services, sheet())
    assert cells(read(client, env, document_id).json(), "Mobile") == [None] * 3
    restored = read(client, env, document_id, "privileged", rehydrate=True).json()
    assert cells(restored, "Mobile") == MOBILES


def test_the_vault_never_holds_a_whole_aadhaar_from_a_column(services):
    document_id = process(services, sheet())
    kept = services.vault.load(document_id)
    assert sorted(v for v in kept.values() if "XXXX" in v) == ["XXXX-XXXX-1094", "XXXX-XXXX-3380"]
    assert not any("7736" in v or "4455" in v for v in kept.values())
    assert {"Ravi Kumar", "Asha Devi Rao", "98450 12345", "70123 45678"} <= set(kept.values())


# ---- Erasure, logs and storage ----


def test_erasure_removes_the_cells_too(client, env, services):
    document_id = process(services, sheet())
    assert services.vault.load(document_id)
    reply = client.delete(f"/documents/{document_id}", headers=headers(env, "admin"))
    assert reply.status_code == 200
    for rehydrate in (False, True):
        role = "privileged" if rehydrate else "viewer"
        assert read(client, env, document_id, role, rehydrate).status_code == 404
    with pytest.raises(KeyGone):
        services.vault.load(document_id)
    assert not erase_document(services, document_id)
    assert_no_pii(storage_text(services.settings.data_folder), SECRETS)


def test_no_personal_value_reaches_a_log_or_the_storage(client, env, services, capfd):
    document_id = process(services, sheet())
    read(client, env, document_id)
    read(client, env, document_id, "privileged", rehydrate=True)
    seen = capfd.readouterr()
    assert_no_pii(seen.out + seen.err, SECRETS)
    assert_no_pii(storage_text(services.settings.data_folder), SECRETS)


# ---- Free text and limits ----


def test_when_detection_is_incomplete_text_cells_are_blanked_but_personal_columns_follow_the_rules(
    client, env, services, fake_finder
):
    fake_finder.ready = False
    body = read(client, env, process(services, sheet())).json()
    assert cells(body, "Notes") == [None] * 3
    assert cells(body, "Customer Name") == ["<PERSON_1>", "<PERSON_2>", "<PERSON_1>"]
    assert cells(body, "Aadhaar")[0] == "XXXX-XXXX-1094"


def test_a_finding_in_a_note_is_still_cleaned_and_restorable_as_before(services):
    notes = ["call 90000 00012 today", "Meter replaced", "ok"]
    document_id = process(services, sheet(notes=notes))
    assert "90000 00012" in services.vault.load(document_id).values()


def test_ten_thousand_rows_stay_quick(client, env, services):
    count = 10_000
    names = [f"Person{n:05d} Kumar{n:05d}" for n in range(count)]
    aadhaars = [f"{4000 + n % 5000} {1000 + n % 7000} {n:04d}" for n in range(count)]
    mobiles = [f"9{n:09d}" for n in range(count)]
    data = sheet(names, aadhaars, mobiles, ["x"] * count)
    started = time.monotonic()
    document_id = process(services, data)
    took = time.monotonic() - started
    body = read(client, env, document_id).json()
    assert len(cells(body, "Customer Name")) == count
    assert cells(body, "Customer Name")[-1] == f"<PERSON_{count}>"
    restored = read(client, env, document_id, "privileged", rehydrate=True).json()
    assert cells(restored, "Customer Name") == names
    assert took < 60, took


def test_the_vault_holds_one_entry_per_kind_of_column(services):
    document_id = process(services, sheet())
    with closing(services.db.connect()) as conn:
        rows = conn.execute("SELECT kind FROM vault WHERE document_id = ?", (document_id,))
        assert {Kind(kind) for (kind,) in rows} == {Kind.PERSON, Kind.AADHAAR, Kind.PHONE}
