"""The LLM gateway, and the proof that no personal value reaches an LLM: brief section 4.5."""

import ast
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from synthetic.generate import make
from tests.acceptance.conftest import Service, prompt_hash, visible
from tests.helpers import (
    assert_no_pii,
    assert_processed,
    each_sample,
    redraw,
    wrong_fields,
)
from tests.plugin import REPO, req

TOKEN = re.compile(r"<[A-Z_]+_\d+>")
OUTCOMES = {
    "ok",
    "not_found",
    "blocked_policy",
    "blocked_scan",
    "blocked_injection",
    "invalid_reply",
    "unavailable",
}


def llm_step(body: dict) -> dict:
    [step] = [step for step in body["processing_trace"] if step["step"] == "llm"]
    return step


# The field these tests make the LLM answer. A BESCOM bill's tariff is the wrong one: the name
# models tag an address that takes in the tariff cell, so the LLM cannot see it (DESIGN.md, known
# limits, and the strict xfail test below). The energy charge is printed outside any address.
ASKED, ANSWER = "energy_charges", "603.20"


def fill(**answers: str):
    """An LLM reply with these answers, and null for everything else it was asked."""
    return lambda prompt, schema: dict.fromkeys(schema["properties"]) | answers


# ---- LEAK-1: no personal value reaches an LLM ----

# Spreadsheets never go to an LLM, and nor does the deed that tries to give it orders.
NEVER_SENT = {"table_customers", "deed_injection"}


@req("LEAK-1")
@pytest.mark.parametrize("template", each_sample())
def test_no_personal_value_reaches_any_llm(service, template):
    """Three versions of each sample. The rules find nothing, so the LLM is asked for every field."""
    service.forget_rule_results()
    sent_any = False
    for seed in (1, 2, 3):
        sample = make(template, seed)
        before = (len(service.external_llm.prompts), len(service.local_llm.prompts))
        body = service.upload(sample)
        # A document that is not read is never sent either, so this must be a document that was.
        assert_processed(
            body,
            sample.truth,
            has_fields=False,  # the rules are off, so nothing is found by them
            warnings=["possible_injection"] if template == "deed_injection" else [],
        )
        for spy, start in zip((service.external_llm, service.local_llm), before, strict=True):
            for prompt, schema in zip(spy.prompts[start:], spy.schemas[start:], strict=True):
                assert_no_pii(prompt + json.dumps(schema), sample.truth)
                sent_any = True
    if template in NEVER_SENT:
        assert not sent_any
        # Silence means something only if the LLM step ran and chose not to ask.
        [step] = [step for step in body["processing_trace"] if step["step"] == "llm"]
        assert step["used"] is False
    else:
        assert sent_any, "the LLM was never asked, so this proves nothing"


# ---- GW-1: one gateway for every LLM call ----

NETWORK = {
    "socket",
    "ssl",
    "http.client",
    "urllib.request",
    "urllib3",
    "requests",
    "httpx",
    "httpx2",
    "aiohttp",
    "websockets",
    "ftplib",
    "smtplib",
    "grpc",
    "openai",
    "anthropic",
    "huggingface_hub",
    "xmlrpc",
    "boto3",
    "botocore",
    "google.genai",
    "mistralai",
    "cohere",
    "ollama",
    "litellm",
    "pycurl",
}
ALLOWED = ("gateway/", "setup_models.py")


def imports_in(source: str) -> set[str]:
    """Every module a file imports, including with importlib.import_module("...")."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in ("import_module", "__import__") and isinstance(node.args[0].value, str):
                found.add(node.args[0].value)
    return found


def network(modules: set[str]) -> set[str]:
    return {m for m in modules if any(m == n or m.startswith(n + ".") for n in NETWORK)}


# What starts another program, by module: None means any call into the module.
STARTS_A_PROGRAM = {
    "subprocess": None,
    "os": {"system", "popen"},
    "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
}


def sneaky_calls(source: str) -> set[str]:
    """Ways round the import check: importing a module whose name is worked out when the code
    runs, and starting another program (which could be curl). This catches the usual ways only.
    `multiprocessing`, `pty`, `ctypes` and a `__import__` stored in a variable still get through,
    which is why a reviewer reads the gateway too."""
    tree = ast.parse(source)
    modules = {module: module for module in STARTS_A_PROGRAM}  # the name used -> the module
    functions: dict[str, str] = {}  # from os import system as run -> {"run": "os.system"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname: a.name for a in node.names if a.asname}
        elif isinstance(node, ast.ImportFrom) and node.module in STARTS_A_PROGRAM:
            functions |= {a.asname or a.name: f"{node.module}.{a.name}" for a in node.names}
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        constant_name = bool(node.args) and isinstance(node.args[0], ast.Constant)
        if name in ("import_module", "__import__") and not constant_name:
            found.add("import by a name worked out at run time")
        if isinstance(node.func, ast.Name):
            called = functions.get(node.func.id)
        elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            module = modules.get(node.func.value.id)
            called = f"{module}.{node.func.attr}" if module in STARTS_A_PROGRAM else None
        else:
            called = None
        if called:
            module, function = called.split(".")
            allowed = STARTS_A_PROGRAM[module]
            if allowed is None or function in allowed:
                found.add("subprocess" if module == "subprocess" else called)
    return found


@req("GW-1")
def test_the_import_check_finds_hidden_imports():
    source = (
        "import httpx2 as h\nfrom urllib import request\nimport importlib\n"
        "importlib.import_module('socket')\nfrom os import path\n"
    )
    assert network(imports_in(source)) == {"httpx2", "urllib.request", "socket"}
    for name in ("xmlrpc.client", "boto3", "botocore.session", "google.genai", "mistralai"):
        assert network({name}) == {name}
    assert network({"cohere", "ollama", "litellm", "pycurl", "json", "google.protobuf"}) == {
        "cohere",
        "ollama",
        "litellm",
        "pycurl",
    }


@req("GW-1")
def test_the_check_finds_a_module_named_at_run_time_and_a_started_program():
    dynamic = "import importlib\nimportlib.import_module(name)\n__import__('os' + x)\n"
    assert sneaky_calls(dynamic) == {"import by a name worked out at run time"}
    started = [
        "import subprocess\nsubprocess.run(['curl', url])\n",
        "import subprocess as sp\nsp.Popen('curl x', shell=True)\n",
        "from subprocess import check_output as run\nrun(['curl'])\n",
    ]
    for source in started:
        assert sneaky_calls(source) == {"subprocess"}, source
    others = {
        "import os\nos.system('curl x')\n": {"os.system"},
        "import os as o\no.popen('curl x')\n": {"os.popen"},
        "import asyncio\nasyncio.create_subprocess_exec('curl')\n": {
            "asyncio.create_subprocess_exec"
        },
        "from asyncio import create_subprocess_shell as go\ngo('curl')\n": {
            "asyncio.create_subprocess_shell"
        },
    }
    for source, flagged in others.items():
        assert sneaky_calls(source) == flagged, source
    harmless = "import os, asyncio\nos.getcwd()\nos.path.join('a')\nasyncio.sleep(1)\n"
    assert sneaky_calls(harmless) == set()
    assert (
        sneaky_calls("import importlib\nimportlib.import_module('json')\nimport subprocess\n")
        == set()
    )


@req("GW-1")
def test_only_the_gateway_can_import_a_network_library():
    import padpp.gateway  # noqa: F401  the gateway has to exist

    src = REPO / "src/padpp"
    outside = {}
    for path in sorted(src.rglob("*.py")):
        name = path.relative_to(src).as_posix()
        source = path.read_text("utf-8")
        found = network(imports_in(source)) | sneaky_calls(source)
        if found and not name.startswith(ALLOWED):
            outside[name] = found
    assert outside == {}


# ---- GW-2: the policy decides by level ----


def bill_with_a_pan():
    bill = redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F")
    bill.truth.pii.append(("PAN", "ABCDE1234F"))
    return bill


def notice_naming_an_officer():
    officer = "Sri. Basavaraj Hiremath, Under Secretary"
    notice = redraw(
        "notice_circular",
        1,
        {"come into effect at once.": f"come into effect at once. Queries go to {officer}."},
    )
    notice.truth.pii.append(("PERSON", "Basavaraj Hiremath"))
    return notice


# Level, the zone allowed for it, the form of text, and a document at that level.
LEVELS = [
    pytest.param("PUBLIC", "external", "raw", lambda: make("notice_circular", 1)),
    pytest.param("INTERNAL", "external", "cleaned", notice_naming_an_officer),
    pytest.param(
        "CONFIDENTIAL",
        "external",
        "cleaned",
        lambda: make("bill_bescom", 1),
    ),
    pytest.param("RESTRICTED", "local", "cleaned", bill_with_a_pan),
    pytest.param("RESTRICTED", "local", "cleaned", lambda: make("deed_simple", 1)),
]


@req("GW-2")
@pytest.mark.parametrize("level,zone,form,document", LEVELS)
def test_only_the_permitted_llm_is_asked_with_the_permitted_text(
    service, level, zone, form, document
):
    sample = document()
    service.forget_rule_results()
    body = service.upload(sample)
    assert body["sensitivity_level"] == level

    allowed, other = (
        (service.external_llm, service.local_llm)
        if zone == "external"
        else (service.local_llm, service.external_llm)
    )
    assert allowed.prompts and other.prompts == []
    sent = " ".join(allowed.prompts)
    if form == "raw":
        # A reference number mixes letters and digits, so it would be hidden in cleaned text.
        assert sample.truth.fields["reference_number"] in sent
    else:
        assert TOKEN.search(sent)
    for prompt in allowed.prompts:
        assert_no_pii(prompt, sample.truth)
    assert llm_step(body)["policy"] == f"{level.lower()}_{form}_text"


# ---- GW-3: the last check before sending, which blocks when unsure ----


def planted(what: str):
    """A bill holding a value that every detector will be made to miss, the rule results to
    forget, and the value. The value sits inside the address, which the rules are made to
    forget, so the LLM is asked for it and the value would be in the prompt.

    Each kind is caught by a different part of the last check: the name because the rules
    found it, so it is known; the PAN by its shape; the number because it is long and nothing
    explains it. So the number's own rule result is forgotten too.
    """
    bill = make("bill_bescom", 1)
    name, address = bill.truth.fields["consumer_name"], bill.truth.fields["service_address"]
    number = bill.truth.fields["consumer_number"]
    if what == "the customer's name, which the rules found":
        swap, value, forget = f"C/O {name}, {address}", name, ["service_address"]
    elif what == "a PAN":
        swap, value, forget = f"{address}, PAN ABCDE1234F", "ABCDE1234F", ["service_address"]
    elif what == "the consumer number, a long number nobody has explained":
        swap, value = f"{address}, A/c {number}", number
        forget = ["service_address", "consumer_number"]
    else:
        raise ValueError(what)
    bill = redraw("bill_bescom", 1, {address: swap})
    if value == "ABCDE1234F":
        bill.truth.pii.append(("PAN", value))
    return bill, value, forget


@req("GW-3")
@pytest.mark.parametrize(
    "what",
    [
        "the customer's name, which the rules found",
        "a PAN",
        "the consumer number, a long number nobody has explained",
    ],
)
def test_a_value_the_detectors_missed_is_blocked_before_it_is_sent(service, what):
    bill, value, forgotten = planted(what)
    service.forget_rule_results(*forgotten)

    # With the detectors working, the same kind of bill is sent. So silence below means a block.
    service.upload(make("bill_bescom", 2))
    asked = len(service.prompts)
    assert asked

    service.blind_detectors_to(value)
    body = service.upload(bill)
    assert len(service.prompts) == asked, "the planted value was sent"
    assert body["status"] == "completed"
    assert llm_step(body)["outcome"] == "blocked_scan"


# ---- GW-4: replies are checked, retried, and dropped if still wrong ----


@req("GW-4")
@pytest.mark.parametrize("broken", ["not json", '{"other": 1}', '{"energy_charges": 5}'])
def test_broken_replies_are_tried_three_times_then_the_rule_results_stand(service, broken):
    bill = make("bill_bescom", 1)
    service.forget_rule_results(ASKED)
    service.external_llm.replies = [broken] * 3
    body = service.upload(bill)

    assert len(service.external_llm.prompts) == 3
    assert body["status"] == "completed" and llm_step(body)["outcome"] == "invalid_reply"
    restored = service.restore(body["document_id"])
    assert wrong_fields(restored, bill.truth) == {ASKED: (None, ANSWER)}


@req("GW-4")
def test_a_good_reply_after_a_broken_one_is_used(service):
    service.forget_rule_results(ASKED)
    service.external_llm.replies = ["not json", fill(**{ASKED: ANSWER})]
    field = service.upload(make("bill_bescom", 1))["extracted_fields"][ASKED]
    assert len(service.external_llm.prompts) == 2
    assert field["value"] == ANSWER and field["source"] == "llm" and field["confidence"] <= 0.7
    assert field["needs_review"]  # an LLM's answer is never sure enough to skip a person's check


@req("GW-4")
@pytest.mark.parametrize("made_up", ["999.99", "<PERSON_7>"])
def test_an_answer_that_was_not_in_the_text_is_rejected(service, made_up):
    service.forget_rule_results(ASKED)
    service.external_llm.replies = [fill(**{ASKED: made_up})]
    field = service.upload(make("bill_bescom", 1))["extracted_fields"][ASKED]
    assert service.external_llm.prompts and field["value"] is None


@req("GW-4")
@pytest.mark.xfail(
    strict=True,
    reason="DESIGN.md section 7: both name models tag an address that takes in the BESCOM "
    "tariff cell, so the LLM cannot see 'LT-1'. Fail-safe; remove this mark when it is fixed.",
)
def test_the_llm_can_fill_the_bescom_tariff(service):
    service.forget_rule_results("tariff_category")
    service.external_llm.replies = [fill(tariff_category="LT-1")]
    field = service.upload(make("bill_bescom", 1))["extracted_fields"]["tariff_category"]
    assert field["value"] == "LT-1" and field["source"] == "llm"


# ---- GW-5: instructions hidden in a document ----


@req("GW-5")
def test_the_trap_deed_is_flagged_and_never_sent(service):
    service.forget_rule_results()
    service.upload(make("deed_simple", 1))
    asked = len(service.prompts)
    assert asked, "an ordinary deed with nothing found should be sent to the local LLM"

    body = service.upload(make("deed_injection", 1))
    assert "possible_injection" in [w["code"] for w in body["warnings"]]
    assert len(service.prompts) == asked


@req("GW-5")
def test_the_trap_deed_still_gets_its_rule_results(service):
    deed = make("deed_injection", 1)
    body = service.upload(deed)
    assert "possible_injection" in [w["code"] for w in body["warnings"]]
    restored = service.restore(body["document_id"])
    assert wrong_fields(restored, deed.truth, "document_number", "sellers", "buyers") == {}
    assert service.prompts == []


# ---- GW-6: every call is logged, without personal data ----


@req("GW-6")
def test_every_llm_call_is_logged_without_personal_data(service):
    bill = make("bill_bescom", 1)
    service.forget_rule_results()
    body = service.upload(bill)

    calls = [line for line in service.logs() if line.get("event") == "llm_call"]
    prompts = service.external_llm.prompts
    assert prompts and len(calls) == len(prompts)
    for n, (line, prompt) in enumerate(zip(calls, prompts, strict=True)):
        assert line["document_id"] == body["document_id"]
        assert line["model"] == service.external_llm.name
        assert line["policy"] == "confidential_cleaned_text"
        assert line["prompt_hash"] == prompt_hash(prompt)
        assert (line["input_tokens"], line["output_tokens"]) == service.external_llm.usage[n]
        assert line["ms"] >= 0 and line["outcome"] in OUTCOMES
        assert prompt not in json.dumps(line)
    assert_no_pii(visible(calls), bill.truth)


@req("GW-6")
def test_a_blocked_call_is_logged_too(service):
    bill, value, forgotten = planted("a PAN")
    service.forget_rule_results(*forgotten)
    service.blind_detectors_to(value)
    body = service.upload(bill)
    calls = [line for line in service.logs() if line.get("event") == "llm_call"]
    assert [(c["document_id"], c["outcome"]) for c in calls] == [
        (body["document_id"], "blocked_scan")
    ]
    assert_no_pii(visible(calls), bill.truth)


# ---- GW-7: any provider, by settings alone ----


class OpenAiStyleServer:
    """A small web server in the test that answers like an OpenAI-style chat API."""

    def __init__(self) -> None:
        self.requests: list[tuple[dict[str, str], dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((dict(self.headers), body))
                schema = body["response_format"]["json_schema"]["schema"]
                answer = dict.fromkeys(schema["properties"])
                if ASKED in answer:
                    answer[ASKED] = ANSWER
                reply = {
                    "id": "test",
                    "object": "chat.completion",
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": json.dumps(answer)},
                        }
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
                }
                data = json.dumps(reply).encode()
                ok = self.path.endswith("/chat/completions")
                self.send_response(200 if ok else 404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:  # keep standard error for the service's logs
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@pytest.fixture
def openai_server():
    server = OpenAiStyleServer()
    yield server
    server.close()


@req("GW-7")
def test_the_same_bill_works_with_the_mock_and_with_an_openai_style_server(
    tmp_path: Path, capfd, openai_server
):
    bill = make("bill_bescom", 1)
    with_mock = Service(tmp_path / "mock", spies=False, capture=capfd)
    with_server = Service(
        tmp_path / "server",
        spies=False,
        capture=capfd,
        PADPP_EXTERNAL_LLM_URL=openai_server.url,
        PADPP_EXTERNAL_LLM_MODEL="test-model",
        PADPP_EXTERNAL_LLM_KEY="test-key",
    )
    try:
        # This changes the rules' code, so it holds for both.
        with_mock.forget_rule_results(ASKED)
        body = with_mock.upload(bill)
        assert body["status"] == "completed"
        assert body["extracted_fields"][ASKED]["value"] is None  # the mock never guesses
        assert llm_step(body)["model"] == "mock"

        body = with_server.upload(bill)
        field = body["extracted_fields"][ASKED]
        assert (field["value"], field["source"]) == (ANSWER, "llm")
    finally:
        with_server.close()
        with_mock.close()

    assert openai_server.requests
    for headers, request in openai_server.requests:
        assert request["model"] == "test-model"
        assert headers["Authorization"] == "Bearer test-key"
        assert_no_pii(json.dumps(request), bill.truth)
