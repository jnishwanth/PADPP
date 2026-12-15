"""The policy: which LLM may see a document at each level, and in what form (brief 4.5)."""

import pytest

from padpp.gateway.policy import PolicyError, load_policy
from padpp.models import Sensitivity

PUBLIC, INTERNAL = Sensitivity.PUBLIC, Sensitivity.INTERNAL
CONFIDENTIAL, RESTRICTED = Sensitivity.CONFIDENTIAL, Sensitivity.RESTRICTED
BOTH = {"local", "external"}


def test_the_policy_file_follows_the_brief_table(policy):
    # PUBLIC: external, raw text. INTERNAL: external, cleaned. CONFIDENTIAL: external on
    # tokens, or local. RESTRICTED: local only, or no LLM. A local model may take anything an
    # external one may, as it keeps the text on this machine.
    assert policy.zones(PUBLIC) == ("external", "local")
    assert policy.zones(INTERNAL) == ("external", "local")
    assert policy.zones(CONFIDENTIAL) == ("external", "local")
    assert policy.zones(RESTRICTED) == ("local",)
    assert policy.allows_raw(PUBLIC)
    assert not any(policy.allows_raw(level) for level in (INTERNAL, CONFIDENTIAL, RESTRICTED))


@pytest.mark.parametrize(
    "level,raw,available,zone,name",
    [
        (PUBLIC, True, BOTH, "external", "public_raw_text"),
        (PUBLIC, False, BOTH, "external", "public_cleaned_text"),
        (INTERNAL, False, BOTH, "external", "internal_cleaned_text"),
        (CONFIDENTIAL, False, BOTH, "external", "confidential_cleaned_text"),
        (CONFIDENTIAL, False, {"local"}, "local", "confidential_cleaned_text"),
        (RESTRICTED, False, BOTH, "local", "restricted_cleaned_text"),
    ],
)
def test_the_first_allowed_zone_with_a_provider_is_chosen(
    policy, level, raw, available, zone, name
):
    decision = policy.decide(level, raw, available)
    assert (decision.zone, decision.name) == (zone, name)


def test_restricted_never_falls_back_to_an_external_model(policy):
    decision = policy.decide(RESTRICTED, False, {"external"})
    assert decision.zone is None and decision.name == "restricted_cleaned_text"


@pytest.mark.parametrize("level", [INTERNAL, CONFIDENTIAL, RESTRICTED])
def test_raw_text_goes_out_only_at_public(policy, level):
    """Text sent as it is, with nothing hidden, is only allowed for a PUBLIC document."""
    decision = policy.decide(level, True, BOTH)
    assert decision.zone is None and decision.name == f"{level.name.lower()}_raw_text"


def test_no_provider_at_all_means_no_llm(policy):
    assert policy.decide(CONFIDENTIAL, False, set()).zone is None


GOOD = """
PUBLIC: {zones: [external, local], text: raw}
INTERNAL: {zones: [external, local], text: cleaned}
CONFIDENTIAL: {zones: [external, local], text: cleaned}
RESTRICTED: {zones: [local], text: cleaned}
"""


def test_a_level_may_allow_no_llm_at_all(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text(GOOD.replace("RESTRICTED: {zones: [local]", "RESTRICTED: {zones: []"))
    assert load_policy(path).decide(RESTRICTED, False, BOTH).zone is None


@pytest.mark.parametrize(
    "broken",
    [
        GOOD.replace("RESTRICTED: {zones: [local], text: cleaned}\n", ""),  # a level left out
        GOOD.replace("[local]", "[cloud]"),  # a zone nobody knows
        GOOD.replace("[local]", "[local, local]"),  # a zone twice
        GOOD.replace("text: raw", "text: plain"),  # a form nobody knows
        GOOD + "SECRET: {zones: [external], text: raw}\n",  # a level nobody knows
        GOOD.replace("{zones: [local], text: cleaned}", "{zones: [local], text: cleaned, x: 1}"),
        GOOD.replace("{zones: [local], text: cleaned}", "{text: cleaned}"),  # no zones
        "- not a table\n",
        "PUBLIC: [\n",  # not YAML
    ],
)
def test_a_policy_file_that_is_wrong_stops_the_service(tmp_path, broken):
    path = tmp_path / "policy.yaml"
    path.write_text(broken)
    with pytest.raises(PolicyError):
        load_policy(path)


def test_the_good_file_above_loads(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text(GOOD)
    assert load_policy(path).zones(RESTRICTED) == ("local",)
