"""The gateway as the service builds it: the policy from its config folder, its clock and its
sleep, and the mock in both zones unless a test gives other LLMs."""

from contextlib import closing
from pathlib import Path

import pytest

from padpp.gateway.policy import PolicyError
from padpp.services import build_services
from padpp.settings import Settings
from tests.gateway.conftest import Spy, request


def test_the_service_asks_the_mock_in_both_zones_by_default(services):
    assert {zone: p.name for zone, p in services.providers.items()} == {
        "local": "mock",
        "external": "mock",
    }
    answer = services.gateway.ask(request(document_id="doc-7"))
    assert (answer.outcome, answer.provider, answer.zone) == ("not_found", "mock", "external")
    with closing(services.db.connect()) as conn:
        rows = conn.execute("SELECT document_id, model, outcome FROM llm_calls").fetchall()
    assert rows == [("doc-7", "mock", "not_found")]


def test_the_llms_a_test_gives_are_the_ones_asked_and_waits_use_the_service_sleep(
    env, clock, fake_finder
):
    local, external = Spy("local"), Spy("external")
    external.error = ConnectionError("down")
    waits = []
    services = build_services(
        Settings.from_env(env),
        providers={"local": local, "external": external},
        clock=clock,
        sleep=waits.append,
        finder=fake_finder,
    )
    assert services.gateway.ask(request()).outcome == "unavailable"
    assert len(external.prompts) == 3 and local.prompts == [] and len(waits) == 2


def test_the_policy_comes_from_the_service_config_folder(env, clock, fake_finder):
    (Path(env["PADPP_CONFIG_FOLDER"]) / "policy.yaml").write_text("PUBLIC: {}\n")
    with pytest.raises(PolicyError):
        build_services(Settings.from_env(env), clock=clock, finder=fake_finder)


def test_the_injection_phrases_come_from_the_service_config_folder(env, clock, fake_finder):
    english = Path(env["PADPP_CONFIG_FOLDER"]) / "languages" / "en.yaml"
    english.write_text(english.read_text("utf-8") + "  - tariff lt-1 domestic\n", "utf-8")
    services = build_services(Settings.from_env(env), clock=clock, finder=fake_finder)
    assert services.gateway.ask(request()).outcome == "blocked_injection"
