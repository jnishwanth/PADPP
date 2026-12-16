"""The demo LLM: the mock, but it keeps each prompt it is sent, so a reviewer can watch the gateway.

It is off by default. With PADPP_DEMO_LLM=1 a zone with no address set uses it instead of the
plain mock. What it keeps is the prompt after cleaning and the final scan: exactly what a real
provider would have been sent.
"""

import json

from padpp.gateway.providers.demo import DEMO_FILE, RecordingMock
from padpp.services import _providers_from
from padpp.settings import Settings

SCHEMA = {"type": "object", "properties": {"summary": {"type": ["string", "null"]}}}


def test_each_prompt_it_is_sent_is_kept_and_it_answers_nothing(tmp_path):
    provider = RecordingMock("external", tmp_path)
    reply = provider.complete("first <PERSON_1> prompt", SCHEMA, 5)
    provider.complete("second prompt", SCHEMA, 5)
    assert json.loads(reply.text) == {"summary": None}
    lines = [json.loads(line) for line in (tmp_path / DEMO_FILE).read_text().splitlines()]
    assert [(line["zone"], line["prompt"]) for line in lines] == [
        ("external", "first <PERSON_1> prompt"),
        ("external", "second prompt"),
    ]
    assert lines[0]["fields"] == ["summary"] and lines[0]["at"]


def test_it_is_named_apart_from_the_plain_mock_in_the_audit(tmp_path):
    assert RecordingMock("local", tmp_path).name == "demo"


def test_it_is_off_unless_asked_for(env):
    assert Settings.from_env(env).demo_llm is False
    providers = _providers_from(Settings.from_env(env))
    assert {zone: p.name for zone, p in providers.items()} == {"local": "mock", "external": "mock"}


def test_asked_for_it_takes_the_place_of_the_mock_only(env):
    env |= {
        "PADPP_DEMO_LLM": "1",
        "PADPP_LOCAL_LLM_URL": "http://127.0.0.1:8000/v1",
        "PADPP_LOCAL_LLM_MODEL": "qwen",
    }
    settings = Settings.from_env(env)
    providers = _providers_from(settings)
    # A real model that was set up is still used; only the zone that had the mock records.
    assert providers["local"].name != "demo" and providers["external"].name == "demo"
    assert providers["external"].folder == settings.data_folder
