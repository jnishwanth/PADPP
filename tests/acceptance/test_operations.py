"""Running, security, erasure, reliability, logs, metrics, new types and cost: brief section 5."""

import difflib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from collections import defaultdict
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path

import pytest
from PIL import Image

from synthetic.common import Truth
from synthetic.generate import Sample, make
from tests.acceptance.conftest import (
    MODELS,
    Service,
    assert_not_on_disk,
    stored_originals,
    visible,
    without_timings,
)
from tests.helpers import (
    assert_no_pii,
    digital,
    pdf_of,
    redraw,
    wrong_fields,
)
from tests.plugin import REPO, pending, req

TOKEN = re.compile(r"<[A-Z_]+_\d+>")
KEYS = ["MASTER", "FINGERPRINT", "VIEWER", "PRIVILEGED", "ADMIN"]

# The only fields a log line may have. Anything else could carry free text.
LOG_FIELDS = {
    "at",
    "level",
    "event",
    "document_id",
    "document_type",
    "sensitivity_level",
    "status",
    "step",
    "error",
    "attempt",
    "pages",
    "ms",
    "role",
    "method",
    "route",
    "status_code",
    "model",
    "zone",
    "policy",
    "prompt_hash",
    "input_tokens",
    "output_tokens",
    "outcome",
    "count",
    "kind",
    "port",
}
# What `uv run` itself may say before the service starts. Nothing of ours looks like this.
UV_OWN = re.compile(
    r"(Using CPython|Creating virtual environment|Resolved|Prepared|Installed|Uninstalled"
    r"|Audited|Building|Built|Downloading) "
)
# A value in a log is a number, true or false, or a short code with no spaces in it.
CODE = re.compile(r"[\w.:+\-/{}]{0,100}")


def llm_step(body: dict) -> dict:
    [step] = [step for step in body["processing_trace"] if step["step"] == "llm"]
    return step


def codes(body: dict) -> list[str]:
    return [warning["code"] for warning in body["warnings"]]


def assert_lines_are_safe(lines: list[dict]) -> None:
    assert lines, "nothing was logged"
    for line in lines:
        assert set(line) <= LOG_FIELDS, set(line) - LOG_FIELDS
        for value in line.values():
            assert value is None or isinstance(value, bool | int | float) or CODE.fullmatch(value)


# ---- RUN-1: one command ----


def free_port() -> int:
    with socket.socket() as finder:
        finder.bind(("127.0.0.1", 0))
        return finder.getsockname()[1]


class Started:
    """`uv run padpp`, really started, in an empty folder."""

    def __init__(self, folder: Path):
        if find_spec("padpp.setup_models") and not any(MODELS.glob("*")):
            pytest.skip(f"the models are not in {MODELS}. Run `uv run padpp` once to fetch them.")
        self.folder = folder
        self.url = f"http://127.0.0.1:{free_port()}"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PADPP_", "VIRTUAL_ENV"))}
        env |= {
            "PADPP_PORT": self.url.rsplit(":", 1)[1],
            "PADPP_DATA_FOLDER": str(folder / "data"),
            "PADPP_CONFIG_FOLDER": str(REPO / "config"),
            "PADPP_MODELS_FOLDER": str(MODELS),
            # Nothing may be downloaded during a test.
            "UV_OFFLINE": "1",
            "HF_HUB_OFFLINE": "1",
        }
        # Both streams are kept from the first byte, so that what is printed while starting up
        # is checked too.
        self.stdout = folder / "stdout.log"
        self.stderr = folder / "stderr.log"
        with self.stdout.open("wb") as out, self.stderr.open("wb") as errors:
            self.process = subprocess.Popen(
                ["uv", "run", "--quiet", "--project", str(REPO), "padpp"],
                cwd=folder,
                env=env,
                stdout=out,
                stderr=errors,
                start_new_session=True,  # so the API, the worker and uv can be stopped together
            )
        self._wait_for_health()

    def _wait_for_health(self) -> None:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.stop()
                said = self.stderr.read_text(errors="replace")[-2000:]
                raise AssertionError(f"`uv run padpp` stopped before it answered:\n{said}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=1) as reply:
                    if reply.status == 200:
                        return
            except OSError:
                time.sleep(0.5)
        self.stop()
        raise AssertionError("`uv run padpp` did not answer /health within 3 minutes")

    def keys(self) -> dict[str, str]:
        """The keys the first run wrote to .env, in the folder it was started in."""
        pairs = re.findall(
            r"^(\w+)=['\"]?(.*?)['\"]?$", (self.folder / ".env").read_text(), re.MULTILINE
        )
        return dict(pairs)

    def log_size(self) -> int:
        return self.stdout.stat().st_size + self.stderr.stat().st_size

    def log_lines(self) -> list[str]:
        """Every line either stream has had since the command started, less uv's own."""
        text = self.stdout.read_text(errors="replace") + self.stderr.read_text(errors="replace")
        return [line for line in text.splitlines() if line.strip() and not UV_OWN.match(line)]

    def stop(self) -> None:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()


@pytest.fixture(scope="module")
def started(tmp_path_factory):
    running = Started(tmp_path_factory.mktemp("run"))
    yield running
    running.stop()


@req("RUN-1")
@pending("Task 9")
def test_one_command_starts_the_service(started):
    with urllib.request.urlopen(started.url + "/health", timeout=5) as reply:
        assert reply.status == 200


def upload_for_real(started: Started, sample: Sample, name: str) -> dict:
    import httpx2

    headers = {"X-API-Key": started.keys()["PADPP_VIEWER_KEY"]}
    with httpx2.Client(base_url=started.url, headers=headers, timeout=30) as client:
        reply = client.post("/documents", files={"file": (name, sample.data)})
        assert reply.status_code == 202, reply.text
        document_id = reply.json()["document_id"]
        for _ in range(120):
            body = client.get(f"/documents/{document_id}").json()
            if body["status"] in ("completed", "failed"):
                return body
            time.sleep(0.5)
    raise AssertionError("the document was never processed")


@req("RUN-1")
@pending("Task 9")
def test_the_same_command_starts_the_worker_and_makes_its_own_keys(started):
    body = upload_for_real(started, make("bill_bescom", 1), "bill.pdf")
    assert body["status"] == "completed" and body["document_type"] == "EB_BILL"


@req("OBS-1")
@pending("Task 9")
def test_the_running_service_logs_only_json_without_personal_data(started):
    bill = make("bill_tangedco", 2)
    name = f"{bill.truth.fields['consumer_name']} bill.pdf"
    before = started.log_size()
    upload_for_real(started, bill, name)
    assert started.log_size() > before, "the upload was not logged at all"
    lines = started.log_lines()
    assert lines, "nothing was logged"
    # From the first line, on both streams: starting up is where a stray print would be.
    for line in lines:
        try:
            assert_lines_are_safe([json.loads(line)])
        except ValueError:
            raise AssertionError(f"a line that isn't JSON: {line[:80]!r}") from None
    assert_no_pii("\n".join(lines), bill.truth)


# ---- SEC-1: secrets ----

SECRETS = {
    "a private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "an AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "an OpenAI-style key": r"\bsk-[A-Za-z0-9_-]{20,}",
    "a GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    "a Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "a Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "a Google key": r"\bAIza[0-9A-Za-z_-]{35}",
    "a key or password set to a value": (
        r"(?i)(?:key|secret|password|token)['\"]?\s*[=:]\s*['\"]?[A-Za-z0-9+/_-]{20,}"
    ),
}


def secrets_in(words: str) -> list[str]:
    return [what for what, shape in SECRETS.items() if re.search(shape, words)]


def files_in_the_repo() -> list[str]:
    """Tracked files, and new ones that would be committed: everything git doesn't ignore."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=REPO,
        capture_output=True,
        check=True,
    )
    return [name for name in listed.stdout.decode().split("\0") if name]


@req("SEC-1")
def test_the_secret_check_finds_planted_secrets():
    # Put together here, so that this file holds no secret itself.
    planted = [
        "-----BEGIN RSA " + "PRIVATE KEY-----",
        "AKIA" + "Q" * 16,
        "sk-" + "a1" * 12,
        "ghp_" + "b2" * 18,
        "hf_" + "c3" * 16,
        'PADPP_MASTER_KEY="' + "d4E5" * 8 + '"',
    ]
    for secret in planted:
        assert secrets_in(f"x = {secret}\n"), secret
    assert secrets_in("PADPP_MASTER_KEY=\nkey = 'short'\ntokens: 1200") == []


@req("SEC-1")
def test_no_secret_is_in_the_repo():
    assert ".env" not in files_in_the_repo()
    ignored = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO, check=False)
    assert ignored.returncode == 0, ".env must be ignored by git"
    found = {}
    for name in files_in_the_repo():
        path = REPO / name
        data = path.read_bytes() if path.is_file() else b""
        hits = secrets_in(data.decode("utf-8", errors="ignore")) if b"\0" not in data[:8192] else []
        if hits:
            found[name] = hits
    assert found == {}


@req("SEC-1")
@pending("Task 9")
@pytest.mark.parametrize("key", KEYS)
def test_the_service_will_not_start_with_a_key_missing(tmp_path, key):
    from padpp.services import build_services
    from padpp.settings import Settings

    complete = Service(tmp_path)
    assert complete.http.get("/health").status_code == 200  # with every key, it starts
    complete.close()

    missing = {k: v for k, v in complete.env.items() if k != f"PADPP_{key}_KEY"}
    with pytest.raises(Exception, match=f"PADPP_{key}_KEY"):
        build_services(Settings.from_env(missing))


# ---- SEC-2: originals are encrypted ----


def stored_files(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path.is_file()]


def pieces(data: bytes, size: int = 32, every: int = 1024) -> list[bytes]:
    return [data[at : at + size] for at in range(0, len(data) - size, every)]


@req("SEC-2")
@pending("Task 9")
def test_the_stored_file_holds_none_of_the_original(service):
    bill = make("bill_bescom", 1)
    name = f"{bill.truth.fields['consumer_name']} bill.pdf"
    document_id = service.send(bill, name)
    for _ in ("queued", "done"):
        assert stored_originals(service.data, bill), "the original was not kept"
        for path in stored_files(service.data):
            data = path.read_bytes()
            assert not any(piece in data for piece in pieces(bill.data)), path.name
        assert_not_on_disk(service.data, bill.truth, name)
        service.work(document_id)


_writes: list[list[str]] = []


def _note_writes(event: str, args: tuple) -> None:
    if _writes and event == "open":
        path, mode, flags = args
        writing = (
            any(c in mode for c in "wax+")
            if isinstance(mode, str)
            else bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        )
        if writing and not isinstance(path, int):
            _writes[-1].append(os.fsdecode(path))


sys.addaudithook(_note_writes)  # Python can't remove one, so it does nothing until switched on


@req("SEC-2")
@pending("Task 9")
def test_nothing_is_written_outside_the_data_folder(service):
    """A large upload is where web frameworks quietly spill to a temp file."""
    noise = Image.effect_noise((1600, 1600), 120).convert("L")
    big = Sample(
        "minutes.pdf",
        pdf_of("Minutes of the annual sports day", picture=noise),
        Truth("UNKNOWN", {}, [], []),
    )
    assert len(big.data) > 2_000_000
    _writes.append([])
    try:
        service.upload(big)
    finally:
        written = _writes.pop()
    data = service.data.resolve()
    outside = [
        path
        for path in written
        if not Path(path).resolve().is_relative_to(data) and "__pycache__" not in path
    ]
    assert outside == []


# ---- SEC-3: files are deleted on time ----


@req("SEC-3")
@pending("Task 19")
@pytest.mark.parametrize("hours", [None, 2])
def test_originals_are_deleted_once_their_time_is_up(service, hours):
    """Kept for 24 hours unless the setting says otherwise."""
    if hours:
        service.env["PADPP_KEEP_ORIGINALS_HOURS"] = str(hours)
    keep = hours or 24
    bill = make("bill_bescom", 1)
    document_id = service.upload(bill)["document_id"]
    originals = stored_originals(service.data, bill)
    sealed = [p.read_bytes() for p in originals]
    assert originals

    service.clock.add(hours=keep - 1)
    service.sweep()
    assert all(path.exists() for path in originals)

    service.clock.add(hours=2)
    service.sweep()
    left = [path.read_bytes() for path in stored_files(service.data)]
    for blob in sealed:
        assert not any(piece in data for piece in pieces(blob) for data in left)
    assert service.read(document_id)["status"] == "completed"  # the result itself stays


# ---- DPDP-1: erasing a person ----


def blobs_of(service: Service, *document_ids: str) -> list[bytes]:
    """Every stored blob that belongs to these documents, in any table."""
    found = []
    for (table,) in service.sql("SELECT name FROM sqlite_master WHERE type = 'table'"):
        columns = [row[1] for row in service.sql(f"PRAGMA table_info('{table}')")]
        if "document_id" in columns:
            marks = ",".join("?" * len(document_ids))
            rows = service.sql(
                f"SELECT * FROM '{table}' WHERE document_id IN ({marks})", *document_ids
            )
            found += [v for row in rows for v in row if isinstance(v, bytes) and len(v) >= 16]
    return found


@req("DPDP-1")
@pending("Task 19")
def test_one_request_by_pan_erases_every_linked_document(service):
    first = make("deed_simple", 1)
    pan = first.truth.fields["sellers.0.pan"]
    # The same person buys land in the second deed.
    second = redraw("deed_simple", 2, {digital("deed_simple", 2).truth.fields["buyers.0.pan"]: pan})
    other = make("deed_simple", 3)
    first_id, second_id = (service.upload(d)["document_id"] for d in (first, second))
    # What could bring them back: their sealed originals, keys and vault entries.
    traces = blobs_of(service, first_id, second_id)
    traces += [p.read_bytes() for d in (first, second) for p in stored_originals(service.data, d)]
    assert traces
    other_id = service.upload(other)["document_id"]

    request = {"kind": "PAN", "value": f"{pan[:5].lower()} {pan[5:]}"}  # written another way
    refused = service.http.post(
        "/erasure-requests", json=request, headers=service.headers("viewer")
    )
    assert refused.status_code == 403
    reply = service.http.post("/erasure-requests", json=request, headers=service.headers("admin"))
    assert (reply.status_code, reply.json()) == (200, {"erased": 2})

    for document_id in (first_id, second_id):
        assert service.get(f"/documents/{document_id}").status_code == 404
        assert (
            service.get(f"/documents/{document_id}?rehydrate=true", "privileged").status_code == 404
        )
    assert service.read(other_id)["status"] == "completed"

    left = [path.read_bytes() for path in stored_files(service.data)]
    for trace in traces:
        assert not any(piece in data for piece in pieces(trace, every=256) for data in left)
    assert_not_on_disk(service.data, first.truth)
    assert service.upload(first)["document_id"] != first_id  # a new upload is a new document


# ---- REL-1: repeats are safe ----


def outcome(body: dict) -> dict:
    """A result, less its ID and the timings in its trace."""
    keep = ("status", "document_type", "sensitivity_level", "extracted_fields", "warnings")
    return without_timings({key: body[key] for key in (*keep, "validation_errors")})


@req("REL-1")
@pending("Task 9")
def test_the_same_file_twice_is_one_document(service):
    bill = make("bill_bescom", 1)
    first = service.upload(bill)
    again = service.post(bill.data, "another name.pdf")
    assert again.status_code in (200, 202)
    assert again.json()["document_id"] == first["document_id"]
    service.work(first["document_id"])
    assert service.read(first["document_id"]) == first


@req("REL-1")
@pending("Task 9")
def test_processing_again_after_a_crash_gives_the_same_result(service, tmp_path):
    bill = make("bill_bescom", 1)
    calls = service.break_rules(times=1, message="the worker stopped half way")
    crashed_once = service.upload(bill)
    assert len(calls) == 2  # one crash, then one clean run

    clean = Service(tmp_path / "clean")
    try:
        assert outcome(crashed_once) == outcome(clean.upload(bill))
    finally:
        clean.close()


# ---- REL-2: retries, with longer waits each time ----


@req("REL-2")
@pending("Task 14")
@pytest.mark.parametrize("failure", ["down", "slow"])
def test_a_failing_llm_is_tried_three_times_with_longer_waits(service, failure):
    service.forget_rule_results("tariff_category")
    service.external_llm.status = service.local_llm.status = failure
    body = service.upload(make("bill_bescom", 1))
    assert body["status"] == "completed"
    assert len(service.external_llm.prompts) == 3
    assert len(service.waits) >= 2 and 0 < service.waits[0] < service.waits[1]


def assert_waits_grow(service: Service) -> None:
    assert len(service.waits) >= 2, service.waits
    assert 0 < service.waits[0] < service.waits[1], service.waits


# An OCR error is tried again three times inside the reading step, with longer waits. A job that
# ends with an error code is not queued again: only a crashed, unfinished job is. So these ask
# for "at least three", never for the exact count a design that also re-queues would break.


@req("REL-2")
@pending("Task 15")
def test_a_failing_ocr_engine_is_tried_again_with_longer_waits(service):
    calls = service.break_ocr(times=2)
    body = service.upload(make("bill_tangedco_scan", 1))
    assert body["status"] == "completed" and len(calls) >= 3
    assert_waits_grow(service)


@req("REL-2")
@pending("Task 15")
def test_an_ocr_engine_that_keeps_failing_is_given_up_after_three_tries(service):
    calls = service.break_ocr(times=99)
    body = service.upload(make("bill_tangedco_scan", 1))
    assert body["status"] == "failed" and re.fullmatch(r"[a-z_]+", body["error"])
    assert len(calls) >= 3
    assert_waits_grow(service)

    # It has been given up, not parked: nothing is queued again, however long the wait.
    tried = len(calls)
    service.clock.add(days=1)
    assert service.running[2].run_once() is False
    assert len(calls) == tried
    assert service.read(body["document_id"])["status"] == "failed"


# ---- REL-3: working without the LLM ----


@req("REL-3")
@pending("Task 14")
def test_rule_results_come_back_with_a_warning_when_the_llm_is_down(service):
    bill = make("bill_bescom", 1)
    service.forget_rule_results("tariff_category")
    service.external_llm.status = service.local_llm.status = "down"
    body = service.upload(bill)
    assert body["status"] == "completed" and "llm_unavailable" in codes(body)
    restored = service.restore(body["document_id"])
    assert wrong_fields(restored, bill.truth) == {"tariff_category": (None, "LT-1")}


# ---- OBS-1: structured logs, without personal data ----


@req("OBS-1")
@pending("Task 9")
def test_every_log_line_is_json_with_only_permitted_fields(service):
    bill, other = make("bill_bescom", 1), make("bill_bescom", 2)
    name = f"{bill.truth.fields['consumer_name']} bill.pdf"  # file names can hold names too
    document_id = service.upload(bill, name=name)["document_id"]
    service.restore(document_id)
    service.get(f"/documents/{document_id}?rehydrate=true", "viewer")
    service.get("/documents/no-such-document")

    # An error whose message holds personal values, as an exception's message can.
    person = other.truth.fields
    service.break_rules(
        times=99, message=f"bad line {person['consumer_name']} {person['service_address']}"
    )
    failed = service.upload(other, name=f"{person['consumer_name']}.pdf")
    assert failed["status"] == "failed" and re.fullmatch(r"[a-z_]+", failed["error"])
    assert_no_pii(visible(failed), other.truth)

    lines = service.logs()
    assert_lines_are_safe(lines)
    for truth in (bill.truth, other.truth):
        assert_no_pii(visible(lines), truth)


# ---- OBS-2: metrics ----


def metrics(service: Service) -> dict[str, float]:
    """Each count, by its name with labels, and by its name alone summed over its labels."""
    reply = service.get("/metrics", None)
    assert reply.status_code == 200
    counts: dict[str, float] = defaultdict(float)
    for line in reply.text.splitlines():
        if line and not line.startswith("#"):
            name, value = line.rsplit(" ", 1)
            counts[name] += float(value)
            if "{" in name:
                counts[name.split("{")[0]] += float(value)
    return counts


@req("OBS-2")
@pending("Task 19")
def test_documents_llm_calls_redactions_and_failures_are_counted(service):
    bill = make("bill_bescom", 1)
    service.upload(bill)
    service.forget_rule_results("tariff_category")
    service.upload(make("bill_bescom", 2))
    damaged = replace(bill, name="damaged.pdf", data=bill.data[: len(bill.data) // 2])
    assert service.upload(damaged)["status"] == "failed"

    counts = metrics(service)
    assert counts['padpp_documents_total{status="completed"}'] == 2
    assert counts['padpp_documents_total{status="failed"}'] == 1
    assert counts["padpp_llm_calls_total"] == len(service.prompts) > 0
    assert counts["padpp_redactions_total"] > 0
    assert_no_pii(service.get("/metrics", None).text, bill.truth)


# ---- EXT-1: a new document type ----

PROPERTY_TAX = '''"""A pretend property tax receipt. A requirement test adds this folder to a copy of the code,
to show that a new document type needs one folder and two lines."""

import re

from padpp.doctypes import HANDLERS
from padpp.doctypes.base import FieldSpec, parse_value
from padpp.models import DocType, Field, Kind, Sensitivity, Source

LABELS = {"assessment_number": "Assessment No", "owner_name": "Owner", "ward": "Ward", "tax_paid": "Tax Paid"}


class PropertyTaxReceipt:
    doc_type = DocType.PROPERTY_TAX_RECEIPT
    base_sensitivity = Sensitivity.CONFIDENTIAL
    keywords = {"property tax": 5, "assessment no": 3, "tax paid": 2, "receipt": 1}
    uses_llm = True
    fields = (
        FieldSpec("assessment_number", "text"),
        FieldSpec("owner_name", "text", kind=Kind.PERSON),
        FieldSpec("ward", "text"),
        FieldSpec("tax_paid", "amount"),
    )

    def extract(self, doc):
        found = {}
        for spec in self.fields:
            match = re.search(rf"^{LABELS[spec.name]}\\s+(\\S.*?)\\s*$", doc.text, re.MULTILINE)
            value = parse_value(spec.value_type, match[1], "en") if match else None
            found[spec.name] = Field(value, 0.95 if value else 0.0, Source.deterministic, spec.kind)
        return found

    def check(self, fields):
        return []

    def sections(self, doc, missing):
        return [(0, len(doc.text))]


HANDLERS[DocType.PROPERTY_TAX_RECEIPT] = PropertyTaxReceipt()
'''

RUN_THE_COPY = """
import json, sys
from pathlib import Path
import padpp
assert padpp.__file__.startswith(sys.argv[1]), padpp.__file__
from tests.acceptance.conftest import Service
from tests.acceptance.test_operations import receipt
service = Service(Path(sys.argv[2]))
if sys.argv[3] == "forget":
    service.forget_rule_results("ward")
body = service.upload(receipt())
print(json.dumps({"seen": body, "restored": service.restore(body["document_id"]), "prompts": service.prompts}))
service.close()
"""


def receipt() -> Sample:
    lines = [
        "MADE-UP CITY CORPORATION",
        "PROPERTY TAX RECEIPT",
        ("Assessment No", "PT-9912-4471"),
        ("Owner", "Nagarathna Shetty"),
        ("Ward", "Ward 14"),
        ("Tax Paid", "Rs. 4,250.00"),
        "Property tax for 2026-27 received with thanks. Made-up document for software testing.",
    ]
    fields = {
        "assessment_number": "PT-9912-4471",
        "owner_name": "Nagarathna Shetty",
        "ward": "Ward 14",
        "tax_paid": "4250.00",
    }
    truth = Truth("PROPERTY_TAX_RECEIPT", fields, [("PERSON", "Nagarathna Shetty")], [])
    return Sample("receipt.pdf", pdf_of(*lines), truth)


def with_property_tax(folder: Path) -> Path:
    """A copy of src/padpp with the new folder, and its two lines: the type's name, and the
    line that brings it into the list of types."""
    src = folder / "src"
    shutil.copytree(REPO / "src/padpp", src / "padpp", ignore=shutil.ignore_patterns("__pycache__"))
    (src / "padpp/doctypes/property_tax").mkdir()
    (src / "padpp/doctypes/property_tax/__init__.py").write_text(PROPERTY_TAX)

    models = src / "padpp/models.py"
    before = models.read_text()
    unknown = re.search(r"^( +)UNKNOWN\b.*$", before, re.MULTILINE)
    name = f'{unknown[1]}PROPERTY_TAX_RECEIPT = "PROPERTY_TAX_RECEIPT"\n'
    models.write_text(before[: unknown.start()] + name + before[unknown.start() :])
    types = src / "padpp/doctypes/__init__.py"
    old_types = types.read_text()
    types.write_text(old_types + "from padpp.doctypes import property_tax  # noqa: E402, F401\n")

    added = [
        line
        for old, new in ((before, models.read_text()), (old_types, types.read_text()))
        for line in difflib.ndiff(old.splitlines(), new.splitlines())
        if line[:1] in "+-"
    ]
    assert len(added) == 2 and all(line.startswith("+") for line in added), added
    return src


def run_the_copy(tmp_path: Path, forget: bool) -> dict:
    src = with_property_tax(tmp_path)
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            RUN_THE_COPY,
            str(src),
            str(tmp_path / "service"),
            "forget" if forget else "-",
        ],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(src), str(REPO)])},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.splitlines()[-1])


@req("EXT-1")
@pending("Task 9")
def test_a_new_type_works_with_one_folder_and_two_lines(tmp_path):
    import padpp.doctypes  # noqa: F401  the list of types has to exist

    result = run_the_copy(tmp_path, forget=False)
    truth = receipt().truth
    assert result["seen"]["document_type"] == "PROPERTY_TAX_RECEIPT"
    assert wrong_fields(result["restored"], truth) == {}
    assert TOKEN.fullmatch(result["seen"]["extracted_fields"]["owner_name"]["value"])
    assert_no_pii(visible(result["seen"]), truth)


@req("EXT-1")
@pending("Task 14")
def test_a_new_type_is_protected_before_any_llm_sees_it(tmp_path):
    import padpp.doctypes  # noqa: F401

    result = run_the_copy(tmp_path, forget=True)
    assert result["prompts"]
    for prompt in result["prompts"]:
        assert_no_pii(prompt, receipt().truth)


# ---- COST-1: no LLM when the rules are enough ----


@req("COST-1")
@pending("Task 14")
@pytest.mark.parametrize("template", ["bill_bescom", "bill_tangedco"])
def test_a_complete_bill_makes_no_llm_call(service, template):
    for seed in (1, 2, 3):
        body = service.upload(make(template, seed))
        assert llm_step(body)["used"] is False
    assert service.prompts == []

    # The LLM is there: one missing field and it is asked.
    service.forget_rule_results("tariff_category")
    service.upload(make(template, 4))
    assert service.prompts
