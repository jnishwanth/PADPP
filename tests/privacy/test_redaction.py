import pytest
import yaml

from padpp.models import Kind, Sensitivity
from padpp.privacy.redaction import RedactionRules, Rule
from tests.conftest import CONFIG

HOW = {"token", "mask", "remove"}


def test_rules_depend_on_kind_and_level(rules):
    assert rules.rule(Kind.PERSON, Sensitivity.CONFIDENTIAL).output == "token"
    assert rules.rule(Kind.PAN, Sensitivity.CONFIDENTIAL).output == "mask"
    assert rules.rule(Kind.AADHAAR, Sensitivity.RESTRICTED).llm == "remove"


def test_the_file_says_what_to_do_for_every_kind_and_level():
    data = yaml.safe_load((CONFIG / "redaction.yaml").read_text("utf-8"))
    assert set(data) == {k.value for k in Kind}
    for kind, levels in data.items():
        assert set(levels) == {s.name for s in Sensitivity}, kind
        for level, how in levels.items():
            assert how["llm"] in HOW and how["output"] in HOW, (kind, level)


def test_no_value_is_ever_shown_or_sent_as_it_is(rules):
    # Every rule is token, mask or remove, so nothing in the file can pass a value through.
    for kind in Kind:
        for level in Sensitivity:
            rule = rules.rule(kind, level)
            assert rule.llm in HOW and rule.output in HOW


@pytest.mark.parametrize("level", list(Sensitivity))
def test_aadhaar_and_pan_are_masks_in_the_output_at_every_level(rules, level):
    assert rules.rule(Kind.AADHAAR, level).output == "mask"
    assert rules.rule(Kind.PAN, level).output == "mask"
    assert rules.rule(Kind.AADHAAR, level).llm == "remove"
    assert rules.rule(Kind.AADHAAR, level).vault == "mask"
    assert rules.rule(Kind.PAN, level).vault == "full"


@pytest.mark.parametrize("level", [Sensitivity.CONFIDENTIAL, Sensitivity.RESTRICTED])
@pytest.mark.parametrize(
    "kind",
    [
        Kind.PERSON,
        Kind.ADDRESS,
        Kind.PLACE,
        Kind.SURVEY_NO,
        Kind.PLOT_NO,
        Kind.EXTENT,
        Kind.AMOUNT,
        Kind.CONSUMER_NO,
        Kind.METER_NO,
    ],
)
def test_names_places_property_and_numbers_of_a_deed_or_bill_are_tokens(rules, kind, level):
    rule = rules.rule(kind, level)
    assert rule.llm == "token" and rule.output == "token"


def test_a_missing_kind_or_level_falls_back_to_the_strictest(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text(
        yaml.safe_dump({"PERSON": {"CONFIDENTIAL": {"llm": "token", "output": "token"}}}),
        "utf-8",
    )
    rules = RedactionRules.load(path)
    assert rules.rule(Kind.PERSON, Sensitivity.CONFIDENTIAL).output == "token"
    for missing in (
        rules.rule(Kind.PERSON, Sensitivity.PUBLIC),
        rules.rule(Kind.PHONE, Sensitivity.CONFIDENTIAL),
    ):
        assert (missing.llm, missing.output, missing.vault) == ("remove", "remove", "mask")


def test_a_level_that_leaves_out_llm_or_output_falls_back_to_remove_for_that_part(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text(yaml.safe_dump({"PERSON": {"CONFIDENTIAL": {"llm": "token"}}}), "utf-8")
    rule = RedactionRules.load(path).rule(Kind.PERSON, Sensitivity.CONFIDENTIAL)
    assert (rule.llm, rule.output) == ("token", "remove")


def test_an_empty_file_removes_everything(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text("", "utf-8")
    rule = RedactionRules.load(path).rule(Kind.PERSON, Sensitivity.PUBLIC)
    assert rule == Rule("remove", "remove", "mask")


@pytest.mark.parametrize(
    "text",
    [
        "PERSON: {CONFIDENTIAL: {llm: show, output: token}}",  # not a way to hide
        "PERSON: {CONFIDENTIAL: {llm: token, output: raw}}",
        "PERSON: {CONFIDENTIAL: {llm: token, output: token, vault: plain}}",
        "PERSN: {CONFIDENTIAL: {llm: token, output: token}}",  # a typo in the kind
        "PERSON: {SECRET: {llm: token, output: token}}",  # a typo in the level
        "- a list",
        "PERSON: [x]",
    ],
)
def test_a_wrong_file_is_refused_not_guessed_at(tmp_path, text):
    path = tmp_path / "r.yaml"
    path.write_text(text, "utf-8")
    with pytest.raises(ValueError):
        RedactionRules.load(path)


def test_the_error_names_the_setting_and_not_the_value(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text("PERSON: {CONFIDENTIAL: {llm: K. Murugan, output: token}}", "utf-8")
    with pytest.raises(ValueError) as caught:
        RedactionRules.load(path)
    assert "Murugan" not in str(caught.value)
    assert "PERSON" in str(caught.value)


def test_the_file_is_read_again_by_a_new_load(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text(yaml.safe_dump({"PERSON": {"PUBLIC": {"llm": "token", "output": "token"}}}))
    assert RedactionRules.load(path).rule(Kind.PERSON, Sensitivity.PUBLIC).output == "token"
    path.write_text(yaml.safe_dump({"PERSON": {"PUBLIC": {"llm": "token", "output": "mask"}}}))
    assert RedactionRules.load(path).rule(Kind.PERSON, Sensitivity.PUBLIC).output == "mask"


@pytest.mark.parametrize(
    "kind, value, masked",
    [
        (Kind.AADHAAR, "4821 7736 1094", "XXXX-XXXX-1094"),
        (Kind.AADHAAR, "482177361094", "XXXX-XXXX-1094"),
        (Kind.AADHAAR, "4821-7736-1094", "XXXX-XXXX-1094"),
        (Kind.AADHAAR, "4821 77", "XXXX-XXXX-XXXX"),  # too short to show any of it
        (Kind.AADHAAR, "", "XXXX-XXXX-XXXX"),
        (Kind.PAN, "ABCDE5678F", "XXXXX5678X"),
        (Kind.PAN, "abcde5678f", "XXXXX5678X"),
        (Kind.PAN, "ABCDE 5678 F", "XXXXX5678X"),
        (Kind.CONSUMER_NO, "1234 5678 90", "XXXXXX7890"),
        (Kind.PHONE, "+91 98765 43210", "XXXXXXXX3210"),
        (Kind.METER_NO, "AB12", "XXXX"),
        (Kind.PERSON, "K. Murugan", "XXXX"),
        (Kind.ADDRESS, "12, Gandhi Road, Salem", "XXXX"),
        (Kind.EMAIL, "k.murugan@example.in", "XXXX"),
    ],
)
def test_mask_keeps_at_most_the_last_four_of_an_id_and_nothing_of_a_name(kind, value, masked):
    assert RedactionRules.mask(kind, value) == masked


def test_a_value_too_short_to_hide_part_of_is_masked_whole():
    assert RedactionRules.mask(Kind.PAN, "ABC12") == "XXXXX"
    assert RedactionRules.mask(Kind.CONSUMER_NO, "1234567") == "XXXXXXX"


def test_a_rule_made_without_a_vault_setting_masks_in_the_vault():
    assert Rule("token", "token").vault == "mask"
