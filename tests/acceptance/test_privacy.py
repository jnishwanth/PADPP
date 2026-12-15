"""Protecting personal data: brief section 4.4."""

import re

import pytest

from synthetic.generate import make
from tests.acceptance.conftest import MODELS, assert_error, assert_not_on_disk, visible
from tests.helpers import assert_no_pii, assert_processed, each_sample, redraw
from tests.ocr_models import have_detector_models
from tests.plugin import pending, req

TOKEN = re.compile(r"<[A-Z_]+_\d+>")


# ---- PII-1: at least two ways of finding personal data ----

# Each is a value that some layer should find with no help from the others.
EXAMPLES = [
    ("The receipt quotes ABCDE1234F and was paid in cash.", "ABCDE1234F"),  # an ID, no label
    ("Send the copy to kayalvizhi.e@example.com today.", "kayalvizhi.e@example.com"),
    ("The land was bought from Basavaraj Hiremath last year.", "Basavaraj Hiremath"),  # no label
    # Only GLiNER finds this one, and only Chitragupta (which reads Devanagari) finds the next.
    ("Person to contact: Machhindra Kamthe, Ward 7, Tumakuru", "Ward 7, Tumakuru"),
    ("मुरुगन सेल्वराज ने भुगतान किया", "मुरुगन सेल्वराज"),
    ("Meter No. 4821 was read on the 5th.", "4821"),  # a short number only a label gives away
    ("Thiru. Vetrivel, S/o. Chinnasamy, aged about 58 years", "Chinnasamy"),  # after S/o
    (
        "residing at No. 14, Kamarajar Street, Velachery, Chennai - 600042, hereinafter called",
        "No. 14, Kamarajar Street, Velachery, Chennai - 600042",
    ),
]


def caught(finder, text: str, value: str, **known) -> bool:
    """True if every character of the value lies inside something the finder found."""
    start = text.index(value)
    covered = set()
    for found in finder.find(text, **known):
        covered |= set(range(found.start, found.end))
    return set(range(start, start + len(value))) <= covered


@pytest.fixture(scope="module")
def layers():
    """The detectors, as the service builds them, and a way to run any of them on their own."""
    from padpp.privacy.finder import PiiFinder, build_finder

    if not have_detector_models():
        pytest.skip(f"the detector models are not in {MODELS}. Run `uv run padpp` once first.")
    built = build_finder(MODELS)
    # A half-filled models folder must not run these tests with fewer layers and pass.
    assert built.ready, f"a detector model in {MODELS} is missing or does not load"
    return built.detectors, PiiFinder


def catchers(layers, text: str, value: str) -> set[str]:
    """The detectors that find the value on their own."""
    detectors, finder = layers
    return {d.name for d in detectors if caught(finder([d]), text, value)}


@req("PII-1")
def test_every_example_is_found_by_a_layer_on_its_own(layers):
    for text, value in EXAMPLES:
        assert catchers(layers, text, value), f"no single layer finds {value!r}"


@req("PII-1")
def test_with_any_one_layer_off_the_others_still_find_their_examples(layers):
    detectors, finder = layers
    for off in detectors:
        rest = finder([d for d in detectors if d is not off])
        for text, value in EXAMPLES:
            if catchers(layers, text, value) - {off.name}:
                assert caught(rest, text, value), f"with {off.name} off, {value!r} was missed"


@req("PII-1")
def test_at_least_two_layers_each_find_something_no_other_finds(layers):
    only = [catchers(layers, text, value) for text, value in EXAMPLES]
    assert len({next(iter(names)) for names in only if len(names) == 1}) >= 2


@req("PII-1")
def test_a_value_the_rules_found_is_hidden_with_no_detector_at_all(layers):
    _, finder = layers
    nothing = finder([])
    text = "Paid by VETRIVEL at the counter."
    assert not caught(nothing, text, "VETRIVEL")
    assert caught(nothing, text, "VETRIVEL", known=[_kind("PERSON", "Vetrivel")])


def _kind(kind: str, value: str):
    from padpp.models import Kind

    return (Kind[kind], value)


# ---- PII-2: mask, token or removal, set in redaction.yaml ----


@req("PII-2")
@pending("Task 14")
def test_one_bill_shows_a_token_a_mask_and_a_removal_and_the_file_decides(service):
    # One field is left to the LLM, so that the LLM is asked, with whatever the file says it may
    # see. A document with no LLM call has shown nothing of this requirement.
    service.forget_rule_results("tariff_category")
    service.set_redaction("PERSON", "CONFIDENTIAL", output="token")
    service.set_redaction("CONSUMER_NO", "CONFIDENTIAL", output="mask")
    service.set_redaction("ADDRESS", "CONFIDENTIAL", output="remove")
    bill = make("bill_bescom", 1)
    body = service.upload(bill)
    assert_processed(body, bill.truth)
    assert service.prompts
    for prompt in service.prompts:
        assert_no_pii(prompt, bill.truth)
    fields = body["extracted_fields"]
    number = bill.truth.fields["consumer_number"]
    assert re.fullmatch(r"<PERSON_\d+>", fields["consumer_name"]["value"])
    assert re.fullmatch(rf"[X\W]+{number[-4:]}", fields["consumer_number"]["value"])
    assert fields.get("service_address", {}).get("value") is None
    # Removed from what is shown, not never found: a permitted user still gets it.
    restored = service.restore(body["document_id"])["extracted_fields"]
    assert restored["service_address"]["value"] == bill.truth.fields["service_address"]

    service.set_redaction("PERSON", "CONFIDENTIAL", output="remove")
    service.set_redaction("CONSUMER_NO", "CONFIDENTIAL", output="token")
    service.set_redaction("ADDRESS", "CONFIDENTIAL", output="mask")
    other = make("bill_bescom", 2)
    asked = len(service.external_llm.prompts)  # a CONFIDENTIAL bill goes to the external zone
    body = service.upload(other)
    assert_processed(body, other.truth)
    assert len(service.external_llm.prompts) > asked
    for prompt in service.external_llm.prompts[asked:]:
        assert_no_pii(prompt, other.truth)
    fields = body["extracted_fields"]
    assert fields.get("consumer_name", {}).get("value") is None
    assert re.fullmatch(r"<CONSUMER_NO_\d+>", fields["consumer_number"]["value"])
    assert "X" in fields["service_address"]["value"]
    assert_no_pii(visible(fields), other.truth)


# ---- PII-3: the same person always gets the same token ----


@req("PII-3")
@pending("Task 16")
def test_a_name_written_two_ways_has_one_token_and_two_people_have_two(service):
    deed = redraw(
        "deed_simple",
        17,
        {"agreed to purchase it for": "agreed to purchase it from MANIMARAN S for"},
    )
    assert deed.truth.fields["sellers.0.name"] == "S. Manimaran"
    service.forget_rule_results()
    service.upload(deed)
    sent = " ".join(service.local_llm.prompts)
    for prompt in service.local_llm.prompts:
        assert_no_pii(prompt, deed.truth)

    # The seller, then the buyer: "Thiru. <PERSON_1>, S/o. <PERSON_2>, aged about ..."
    seller, buyer = re.findall(r"(<PERSON_\d+>),? [SDW]/o\. <PERSON_\d+>, aged about", sent)[:2]
    [written_again] = set(re.findall(r"purchase it from (<PERSON_\d+>) for", sent))
    assert written_again == seller != buyer


# ---- PII-4: the vault ----


@req("PII-4")
@pytest.mark.parametrize("template", each_sample())
def test_no_private_value_can_be_read_in_the_data_folder(service, template):
    sample = make(template, 1)
    name = f"{sample.truth.pii[0][1] if sample.truth.pii else 'Basavaraj'} {sample.name}"
    # A document that is not read keeps nothing private, so it must be one that was read.
    assert_processed(service.upload(sample, name=name), sample.truth)
    assert_not_on_disk(service.data, sample.truth, name)


@req("PII-4")
def test_one_documents_key_cannot_open_anothers_vault_entries(service):
    first, second = make("bill_bescom", 1), make("bill_bescom", 2)
    first_id = service.upload(first)["document_id"]
    second_id = service.upload(second)["document_id"]

    # Give the first document the second one's vault entries, as an attacker with the
    # database file might.
    service.sql("DELETE FROM vault WHERE document_id = ?", first_id)
    service.sql("UPDATE vault SET document_id = ? WHERE document_id = ?", first_id, second_id)
    assert service.sql("SELECT count(*) FROM vault WHERE document_id = ?", first_id)[0][0] > 0
    reply = service.get(f"/documents/{first_id}?rehydrate=true", "privileged")
    assert_error(reply, *range(400, 600))  # refused, not a 200 holding something else
    assert_no_pii(reply.text, second.truth)
    assert_no_pii(reply.text, first.truth)


@req("PII-4")
@pending("Task 19")
@pytest.mark.parametrize("days", [None, 10])
def test_vault_entries_vanish_once_their_time_is_up(service, days):
    """Kept for 30 days unless the setting says otherwise."""
    if days:
        service.env["PADPP_KEEP_VAULT_DAYS"] = str(days)
    keep = days or 30
    bill = make("bill_bescom", 1)
    document_id = service.upload(bill)["document_id"]
    real_name = bill.truth.fields["consumer_name"]

    service.clock.add(days=keep - 1)
    service.sweep()
    assert service.restore(document_id)["extracted_fields"]["consumer_name"]["value"] == real_name

    service.clock.add(days=2)
    service.sweep()
    reply = service.get(f"/documents/{document_id}?rehydrate=true", "privileged")
    assert_no_pii(reply.text, bill.truth)
    assert service.sql("SELECT count(*) FROM vault WHERE document_id = ?", document_id) == [(0,)]
    assert_not_on_disk(service.data, bill.truth)


# ---- PII-5: only the service can put real values back ----


@req("PII-5")
@pending("Task 14")
def test_prompts_and_results_hold_tokens_and_a_permitted_user_gets_originals(service):
    bill = make("bill_bescom", 1)
    service.forget_rule_results("consumer_name")

    def answer_with_the_token(prompt: str, schema: dict) -> dict:
        token = re.search(r"<PERSON_\d+>", prompt)[0]
        return dict.fromkeys(schema["properties"]) | {"consumer_name": token}

    service.external_llm.replies = [answer_with_the_token]
    body = service.upload(bill)

    assert service.external_llm.prompts
    for prompt in service.prompts:
        assert_no_pii(prompt, bill.truth)
    field = body["extracted_fields"]["consumer_name"]
    assert TOKEN.fullmatch(field["value"]) and field["source"] == "llm"
    assert_no_pii(visible(body), bill.truth)
    assert_not_on_disk(service.data, bill.truth)

    restored = service.restore(body["document_id"])
    assert (
        restored["extracted_fields"]["consumer_name"]["value"] == bill.truth.fields["consumer_name"]
    )
