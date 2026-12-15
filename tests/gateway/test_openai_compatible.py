"""The connector to any model that speaks the OpenAI chat API, against a small web server on
127.0.0.1 that this test starts. No test reaches the internet."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from padpp.gateway.providers.local_check import NotLocal
from padpp.gateway.providers.openai_compatible import OpenAiCompatible
from padpp.services import build_services
from padpp.settings import Settings, SettingsError
from tests.gateway.conftest import request
from tests.gateway.test_local_check import fake_dns  # noqa: F401  a fixture

SCHEMA = {
    "type": "object",
    "properties": {"tariff_category": {"type": ["string", "null"]}},
    "required": ["tariff_category"],
    "additionalProperties": False,
}
SECRET_BODY = "the server's own error text, which may quote the prompt"


class FakeServer:
    """Answers like an OpenAI-style chat API. `status` other than 200 sends `SECRET_BODY`
    instead; `content` is the model's answer; `delay` makes it slow."""

    def __init__(self):
        self.status = 200
        self.content = json.dumps({"tariff_category": "LT-1"})
        self.delay = 0.0
        self.location = None
        self.raw = None  # a whole body to send instead of a well-formed one
        self.calls = 0
        self.paths: list[str] = []
        self.last: dict = {}
        self.headers: dict = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.calls += 1
                outer.paths.append(self.path)
                outer.headers = dict(self.headers)
                outer.last = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                time.sleep(outer.delay)
                if outer.raw is not None:
                    data = outer.raw.encode()
                elif outer.status == 200:
                    body = {
                        "choices": [{"message": {"role": "assistant", "content": outer.content}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 5},
                    }
                    data = json.dumps(body).encode()
                else:
                    data = SECRET_BODY.encode()
                self.send_response(outer.status)
                if outer.location:
                    self.send_header("Location", outer.location)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def server():
    running = FakeServer()
    yield running
    running.close()


@pytest.fixture
def provider(server):
    return OpenAiCompatible("test-model", "external", server.url, "test-model", "test-key")


@pytest.fixture
def gateway(make_gateway, provider):
    return make_gateway(provider)


def test_sends_the_schema_and_reads_usage(server, provider):
    r = provider.complete("hi", SCHEMA, 5)
    assert server.last["response_format"]["json_schema"]["schema"] == SCHEMA
    assert (r.input_tokens, r.output_tokens) == (12, 5)
    assert json.loads(r.text) == {"tariff_category": "LT-1"}
    assert server.paths == ["/v1/chat/completions"]
    assert server.last["model"] == "test-model"
    assert server.last["messages"] == [{"role": "user", "content": "hi"}]
    assert server.headers["Authorization"] == "Bearer test-key"


def test_no_key_sends_no_authorization(server):
    OpenAiCompatible("m", "local", server.url, "m", None).complete("hi", SCHEMA, 5)
    assert "Authorization" not in server.headers


def test_the_answer_goes_through_the_gateway(server, gateway):
    answer = gateway.ask(request())
    assert (answer.outcome, answer.values) == ("ok", {"tariff_category": "LT-1"})


def test_waits_longer_between_tries_then_gives_up(server, gateway, sleeps):
    server.status = 503
    assert gateway.ask(request()).outcome == "unavailable"
    assert server.calls == 3
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_too_many_requests_is_tried_again(server, gateway, sleeps):
    server.status = 429
    assert gateway.ask(request()).outcome == "unavailable"
    assert server.calls == 3 and len(sleeps) == 2


@pytest.mark.parametrize("status", [401, 403])
def test_wrong_key_is_not_retried(server, gateway, sleeps, status):
    server.status = status
    assert gateway.ask(request()).outcome == "unavailable"
    assert server.calls == 1 and sleeps == []


def test_a_slow_model_is_a_timeout(server, provider):
    server.delay = 1.0
    with pytest.raises(TimeoutError):
        provider.complete("hi", SCHEMA, 0.2)


def test_a_model_that_cannot_be_reached_can_be_tried_again():
    # Nothing listens on port 9 (discard) of this machine.
    dead = OpenAiCompatible("m", "local", "http://127.0.0.1:9/v1", "m", None)
    with pytest.raises(ConnectionError):
        dead.complete("hi", SCHEMA, 2)


def test_a_redirect_is_not_followed(server, gateway):
    # A local address could otherwise forward the prompt to a public one.
    server.status, server.location = 307, server.url + "/elsewhere"
    assert gateway.ask(request()).outcome == "unavailable"
    assert server.paths == ["/v1/chat/completions"]


def test_proxy_settings_from_the_environment_are_ignored(server, provider, monkeypatch):
    # A proxy would see every prompt. Port 9 has nothing on it, so a used proxy would fail.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    assert provider.complete("hi", SCHEMA, 5).input_tokens == 12


@pytest.mark.parametrize("status", [400, 401, 500, 503])
def test_an_error_body_is_never_kept_or_logged(server, provider, capfd, status):
    server.status = status
    with pytest.raises(Exception) as failed:
        provider.complete("hi", SCHEMA, 5)
    assert SECRET_BODY not in str(failed.value) and SECRET_BODY not in repr(failed.value)
    seen = capfd.readouterr()
    assert SECRET_BODY not in seen.out + seen.err


@pytest.mark.parametrize(
    "body",
    ["not json", json.dumps({"choices": []}), json.dumps({"choices": [{"message": {}}]})],
)
def test_a_reply_out_of_shape_is_an_invalid_reply(server, gateway, body):
    # A body the connector cannot read gives an empty answer, which the gateway asks again for.
    server.raw = body
    assert gateway.ask(request()).outcome == "invalid_reply"
    assert server.calls == 3


def test_only_http_addresses_are_accepted():
    with pytest.raises(ValueError):
        OpenAiCompatible("m", "external", "file:///etc/passwd", "m", None)


# ---- In the service ----


@pytest.fixture
def settings(env):
    return lambda **more: Settings.from_env(env | more)


def test_service_refuses_to_start_with_a_fake_local_model(settings, fake_dns):  # noqa: F811
    with pytest.raises(NotLocal):
        build_services(
            settings(PADPP_LOCAL_LLM_URL="https://api.openai.com/v1", PADPP_LOCAL_LLM_MODEL="m")
        )


def test_the_settings_choose_the_connectors(settings, fake_finder, server):
    services = build_services(
        settings(
            PADPP_EXTERNAL_LLM_URL=server.url,
            PADPP_EXTERNAL_LLM_MODEL="test-model",
            PADPP_EXTERNAL_LLM_KEY="k",
        ),
        finder=fake_finder,
    )
    external, local = services.providers["external"], services.providers["local"]
    assert isinstance(external, OpenAiCompatible) and external.name == "test-model"
    assert local.name == "mock"


def test_a_local_model_on_this_machine_is_accepted(settings, fake_finder, server):
    services = build_services(
        settings(PADPP_LOCAL_LLM_URL=server.url, PADPP_LOCAL_LLM_MODEL="qwen"), finder=fake_finder
    )
    assert services.providers["local"].zone == "local"
    assert services.providers["local"].name == "qwen"


@pytest.mark.parametrize("zone", ["LOCAL", "EXTERNAL"])
def test_an_address_without_a_model_name_stops_the_start(env, zone):
    with pytest.raises(SettingsError) as refused:
        Settings.from_env(env | {f"PADPP_{zone}_LLM_URL": "http://127.0.0.1:1/v1"})
    assert refused.value.setting == f"PADPP_{zone}_LLM_MODEL"
