"""The service, used from outside, as the requirement tests see it.

Each test gets the whole service in a temp folder: its own data folder, a copy of config/,
random keys, and two spy LLMs that write down everything they are sent. A clock and a sleep
that the test controls stand in for real time. Requests go through FastAPI's test client, and
the worker is run by hand with `Worker.run_once()`.

The names below are the service as the tests see it. These tests also rely on the following,
which are assumptions about the service that nothing else states:

- `build_services(providers=...)` takes the spies as `{"local": ..., "external": ...}`. A
  provider that can't be reached raises `ConnectionError` or `TimeoutError`.
- `config/redaction.yaml` is laid out as `<KIND>: <LEVEL>: {llm: ..., output: ...}`, each
  one `token`, `mask` or `remove`. A board file is as in config/boards/.
- A spreadsheet's result has the fields `row_count`, `columns` and `rows`. Each column is
  `{name, value_type, kind}`, and each row is a list of cells in the order of the columns.
- `Services.tools.ocr_engine` is the OCR engine in use.
- `padpp.privacy.finder.PiiFinder.find` is where every detector's findings come together.
- The trace has the steps `read`, `classify`, `rules`, `check`, `clean` and `llm`. The `llm`
  step has `used`, `model`, `policy` and `outcome`. The policy is named after the level and
  the form of text, as in `confidential_cleaned_text` or `public_raw_text`.
- Each LLM call is logged as `event: llm_call`, and each use of real values as
  `event: rehydrate`. Log fields come from the list in test_operations.py.
- Settings `PADPP_KEEP_ORIGINALS_HOURS`, `PADPP_KEEP_VAULT_DAYS` and `PADPP_KEEP_RESULTS_DAYS`
  (off unless set) say how long things are kept.
- An OCR error is tried again, three tries in all, inside the reading step, with growing
  waits. A job that ends with a known error code is `failed` and is not put in the queue
  again. Only a job that crashed, and so never finished, is run again. The tests therefore ask
  for "at least three tries", never for an exact count.
- `padpp.privacy.finder.PiiFinder.detectors` is the list of detectors, and `PiiFinder([d])` is a
  finder that uses only the detector `d` (PII-1 asks each layer alone and with one left out).
- The command `uv run padpp` writes the keys it makes to `.env` in the folder it was started in.
- A rehydrate that is refused (no key, a viewer's key) is not logged as `event: rehydrate`. Only
  a granted one is.
- After invalid replies from one zone, the gateway does not fall back to the other zone.
- The `model` in the trace's `llm` step and in the `llm_call` log line is the provider's `name`.
- `DocType` lives in `padpp/models.py`, and the EXT-1 test inserts its new line after the first
  indented `UNKNOWN` there. Its second line is an import at the end of `doctypes/__init__.py`.
- `GET /metrics` needs no key.
- An error reply is `{"error": "<code>"}`, the code being lower-case words joined by `_`, with
  the status 404 for an unknown document, 403 for a role that may not, and 401 or 403 for no key
  or a wrong one. A vault entry that its document's key cannot open gives an error reply too
  (status 400 or above), never the value and never a 200.
- Standard output is empty or JSON, as standard error is. Nothing is printed while starting up
  either, apart from what `uv` itself says.
- Tables that keep an erased document's ID are only the audit tables `access_log` and
  `llm_calls`. Every other table is emptied of it, and a table about a document has a
  `document_id` column (`documents` has `document_id` too).
- GW-1 bans importing a network library and starting another program in `src/padpp/` outside
  `gateway/` and `setup_models.py`. It flags `subprocess`, `os.system`, `os.popen`,
  `asyncio.create_subprocess_exec` and `_shell`, and a module imported by a name worked out at
  run time. It is easy to get round (`multiprocessing`, `pty`, `ctypes`, a `__import__` kept in
  a variable), so it catches slips, not an attack: the gateway is read by a person too.
- If `Services` has a `close()`, it is called when a test is done with the service.
- The data is in a SQLite file in the data folder, with a `vault` table that has a
  `document_id` column.

Only the helpers below know these names, so if one has to change, it changes here, never in
an assertion.
"""

import base64
import hashlib
import json
import re
import secrets
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from synthetic.generate import Sample
from tests.ocr_models import (
    MODELS,
    needs_ocr,
    skip_if_no_detector_models,
    skip_without_detector_models,
    skip_without_ocr_models,
)
from tests.plugin import REPO

ROLES = ("viewer", "privileged", "admin")
FINISHED = ("completed", "failed")


class LlmSpy:
    """A stand-in LLM that writes down everything it is sent.

    `replies` is a queue of answers: text, a dict sent as JSON, or a function of the prompt
    and the schema that returns one of those.
    When it is empty the spy answers null for every field it was asked for, as the mock does.
    Set `status` to "down" or "slow" to make it fail.
    """

    def __init__(self, zone: str):
        self.name = f"{zone}-spy"
        self.zone = zone
        self.prompts: list[str] = []
        self.schemas: list[dict] = []
        self.usage: list[tuple[int, int]] = []  # the token counts it reported for each answer
        self.replies: list[str | dict | Callable[[str, dict], str | dict]] = []
        self.status = "ok"

    def complete(self, prompt: str, schema: dict, timeout: float):
        from padpp.gateway.providers.base import Reply

        self.prompts.append(prompt)
        self.schemas.append(schema)
        if self.status == "down":
            raise ConnectionError("spy is down")
        if self.status == "slow":
            raise TimeoutError("spy is slow")
        reply = self.replies.pop(0) if self.replies else dict.fromkeys(schema["properties"])
        if callable(reply):
            reply = reply(prompt, schema)
        words = reply if isinstance(reply, str) else json.dumps(reply)
        self.usage.append((len(prompt.split()), len(words.split())))
        return Reply(words, *self.usage[-1])

    @property
    def everything_sent(self) -> str:
        return "\n".join([*self.prompts, *map(json.dumps, self.schemas)])


class Clock:
    """The service's time. It moves only when a test or a wait moves it."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def add(self, **duration: float) -> None:
        self.now += timedelta(**duration)


def _is_sqlite(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(16) == b"SQLite format 3\x00"


def random_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def squash(words: str) -> str:
    return re.sub(r"[\W_]+", "", words).casefold()


class Service:
    def __init__(self, folder: Path, spies: bool = True, capture=None, **settings: str):
        # These come first, so that until the service exists, a test fails for that reason.
        from padpp.api.app import create_app  # noqa: F401
        from padpp.services import build_services  # noqa: F401
        from padpp.settings import Settings  # noqa: F401
        from padpp.worker import Worker  # noqa: F401

        self.folder = folder
        self.data = folder / "data"
        self.config = folder / "config"
        shutil.copytree(REPO / "config", self.config)
        self.keys = {role: secrets.token_urlsafe(24) for role in ROLES}
        self.env = {
            "PADPP_DATA_FOLDER": str(self.data),
            "PADPP_CONFIG_FOLDER": str(self.config),
            "PADPP_MODELS_FOLDER": str(MODELS),
            "PADPP_MASTER_KEY": random_key(),
            "PADPP_FINGERPRINT_KEY": random_key(),
            **{f"PADPP_{role.upper()}_KEY": key for role, key in self.keys.items()},
            **settings,
        }
        self.local_llm, self.external_llm = LlmSpy("local"), LlmSpy("external")
        self.spies = spies
        self.clock = Clock()
        self.waits: list[float] = []
        self.patch = pytest.MonkeyPatch()
        self._capture = capture
        self._stderr = ""
        self._running = None

    # ---- Starting ----

    def _sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.clock.add(seconds=seconds)

    @property
    def running(self):
        """Started on first use, so a test can change settings or config before that."""
        if self._running is None:
            from fastapi.testclient import TestClient

            from padpp.api.app import create_app
            from padpp.services import build_services
            from padpp.settings import Settings
            from padpp.worker import Worker

            providers = {"local": self.local_llm, "external": self.external_llm}
            services = build_services(
                Settings.from_env(self.env),
                providers=providers if self.spies else None,
                clock=self.clock,
                sleep=self._sleep,
            )
            services.get_finder = skip_if_no_detector_models(
                services.get_finder, services.settings.models_folder
            )
            # Errors come back as replies, as a user would see them, not as Python errors.
            http = TestClient(create_app(services), raise_server_exceptions=False)
            self._running = (services, http, Worker(services))
        return self._running

    @property
    def services(self):
        return self.running[0]

    @property
    def http(self):
        return self.running[1]

    def restart(self) -> None:
        """Start again on the same data, reading settings and config afresh."""
        if self._running is not None:
            services, http, _ = self._running
            http.close()
            if hasattr(services, "close"):
                services.close()
        self._running = None

    def close(self) -> None:
        self.restart()
        self.patch.undo()

    # ---- Using it ----

    def headers(self, role: str | None) -> dict[str, str]:
        return {"X-API-Key": self.keys[role]} if role else {}

    def get(self, path: str, role: str | None = "viewer"):
        return self.http.get(path, headers=self.headers(role))

    def post(self, data: bytes, name: str, role: str | None = "viewer"):
        if needs_ocr(data):
            skip_without_ocr_models()
        files = {"file": (name, data)}
        return self.http.post("/documents", files=files, headers=self.headers(role))

    def send(self, sample: Sample, name: str | None = None) -> str:
        reply = self.post(sample.data, name or sample.name)
        assert reply.status_code == 202, reply.text
        return reply.json()["document_id"]

    def status(self, document_id: str) -> str:
        return self.read(document_id)["status"]

    def work(self, document_id: str) -> None:
        """Run the worker until this document is done. Between runs the clock moves on, as a
        failed job waits before it is tried again."""
        for _ in range(10):
            self.running[2].run_once()
            if self.status(document_id) in FINISHED:
                return
            self.clock.add(minutes=10)
        raise AssertionError(f"still {self.status(document_id)} after 10 runs of the worker")

    def read(self, document_id: str, role: str = "viewer") -> dict:
        reply = self.get(f"/documents/{document_id}", role)
        assert reply.status_code == 200, reply.text
        return reply.json()

    def restore(self, document_id: str) -> dict:
        """The result with real values, as a privileged user sees it."""
        reply = self.get(f"/documents/{document_id}?rehydrate=true", "privileged")
        assert reply.status_code == 200, reply.text
        return reply.json()

    def upload(self, sample: Sample, name: str | None = None) -> dict:
        """Upload as a viewer, process it, and return what the viewer then sees."""
        document_id = self.send(sample, name)
        self.work(document_id)
        return self.read(document_id)

    def sweep(self) -> None:
        """Delete whatever has expired, as the worker does every few minutes."""
        from padpp.storage.retention import sweep

        sweep(self.services, self.clock())

    @property
    def prompts(self) -> list[str]:
        return self.external_llm.prompts + self.local_llm.prompts

    def logs(self) -> list[dict]:
        """Every line written to standard output or standard error so far, each read as JSON.
        Standard output may be empty, but nothing on it may be anything else."""
        seen = self._capture.readouterr()
        self._stderr += seen.out + seen.err
        lines = []
        for line in self._stderr.splitlines():
            try:
                lines.append(json.loads(line))
            except ValueError:
                raise AssertionError(f"a log line that isn't JSON: {line[:200]!r}") from None
        return lines

    def sql(self, query: str, *values: object) -> list[tuple]:
        """Run SQL on the service's database file, as someone who stole it could."""
        [path] = [p for p in self.data.rglob("*") if p.is_file() and _is_sqlite(p)]
        with closing(sqlite3.connect(path)) as db, db:
            return db.execute(query, values).fetchall()

    # ---- Changing config ----

    def set_redaction(self, kind: str, level: str, **how: str) -> None:
        import yaml

        path = self.config / "redaction.yaml"
        rules = yaml.safe_load(path.read_text("utf-8"))
        rules.setdefault(kind, {}).setdefault(level, {}).update(how)
        path.write_text(yaml.safe_dump(rules, allow_unicode=True), "utf-8")
        self.restart()

    def add_board(self, name: str, board: dict) -> None:
        import yaml

        path = self.config / "boards" / f"{name}.yaml"
        path.write_text(yaml.safe_dump(board, allow_unicode=True), "utf-8")
        self.restart()

    # ---- Breaking parts on purpose ----

    def forget_rule_results(self, *names: str) -> None:
        """Make every document type's rules find nothing, or only forget the fields named, so
        that the LLM is asked as much as possible."""
        from padpp.doctypes import HANDLERS
        from padpp.models import Field, Source

        # Each class once: two types may share one, and patching it twice would stack.
        for kind in {type(handler) for handler in HANDLERS.values()}:
            rules = kind.extract

            def forgetful(this, doc, rules=rules):
                empty = {
                    spec.name: Field(None, 0.0, Source.deterministic, spec.kind)
                    for spec in this.fields
                }
                if not names:
                    return empty
                return rules(this, doc) | {name: empty[name] for name in names if name in empty}

            self.patch.setattr(kind, "extract", forgetful)

    def break_rules(self, times: int, message: str) -> list[int]:
        """Make the rules crash the next few times, with a message that may hold a value."""
        from padpp.doctypes import HANDLERS

        calls: list[int] = []
        for kind in {type(handler) for handler in HANDLERS.values()}:
            rules = kind.extract

            def crashing(this, doc, rules=rules):
                calls.append(1)
                if len(calls) <= times:
                    raise ValueError(message)
                return rules(this, doc)

            self.patch.setattr(kind, "extract", crashing)
        return calls

    def blind_detectors_to(self, *values: str) -> None:
        """Make every detector miss these values, so that only the last check can stop them.
        A finding is cut around the value, not dropped, so the text next to it stays found.
        This needs a finding to be a dataclass with `start` and `end`."""
        from padpp.privacy.finder import PiiFinder

        find = PiiFinder.find

        def half_blind(finder, text, *args, **kwargs):
            return cut_out(find(finder, text, *args, **kwargs), text, values)

        self.patch.setattr(PiiFinder, "find", half_blind)

    def break_ocr(self, times: int) -> list[int]:
        """Make the OCR engine fail the next few times it is asked to read a page."""
        engine = type(self.services.tools.ocr_engine)
        read = engine.read_words
        calls: list[int] = []

        def flaky(this, image, language):
            calls.append(1)
            if len(calls) <= times:
                raise RuntimeError("the OCR engine failed")
            return read(this, image, language)

        self.patch.setattr(engine, "read_words", flaky)
        return calls


def cut_out(findings: list, text: str, values: tuple[str, ...] | list[str]) -> list:
    """The findings, less whatever part of them lies on one of these values in the text, wherever
    the value is written, in any case and with anything between its characters."""
    spans = []
    for value in values:
        shape = r"[\W_]*".join(map(re.escape, squash(value)))
        spans += [match.span() for match in re.finditer(shape, text, re.IGNORECASE)]
    kept = []
    for found in findings:
        pieces = [(found.start, found.end)]
        for start, end in spans:
            pieces = [
                part
                for (a, b) in pieces
                for part in ((a, min(b, start)), (max(a, end), b))
                if part[0] < part[1]
            ]
        kept += [replace(found, start=a, end=b) for a, b in pieces]
    return kept


def without_timings(body: object) -> object:
    """A reply or log line, less the times and token counts, whose numbers mean nothing."""
    if isinstance(body, dict):
        return {
            k: without_timings(v)
            for k, v in body.items()
            if k not in ("ms", "at", "input_tokens", "output_tokens")
        }
    if isinstance(body, list):
        return [without_timings(v) for v in body]
    return body


def visible(body: object) -> str:
    """Everything in a reply that a person could read in it, as one piece of text."""
    return json.dumps(without_timings(body), ensure_ascii=False)


def _decoded(data: bytes) -> list[str]:
    """What a file says as text, in the two ways text is usually stored. Bytes that are not text
    are dropped."""
    return [data.decode(code, errors="ignore") for code in ("utf-8", "utf-16-le")]


def _what_to_look_for(kind: str, value: str) -> tuple[set[str], set[str]]:
    """What gives a value away in a file read as plain text with case, spaces, line breaks and
    punctuation taken out: pieces to look for anywhere, and short numbers, which need more care."""
    pieces = {squash(value)}
    if kind == "ADDRESS":
        # An address wrapped over lines, or stored in parts. The last two are town and district.
        pieces |= {squash(part) for part in value.split(",")[:-2]}
    if kind == "PERSON":  # not the file name: it also holds the board's name, which is no secret
        pieces |= {part.casefold() for part in re.findall(r"[^\W\d_]{6,}", value)}
    # Short pieces turn up by chance in any large file.
    pieces = {piece for piece in pieces if len(piece) >= (6 if kind == "PERSON" else 8)}
    # A number of eight to eleven digits (a phone, a consumer number) turns up by chance when
    # squashing joins the digits of a timestamp, as in 09:00:00.000006. Twelve (an Aadhaar) is
    # long enough to be looked for anywhere.
    numbers = {piece for piece in pieces if piece.isdigit() and len(piece) < 12}
    return pieces - numbers, numbers


def _number_in(digits: str, text: str, squashed: str) -> bool:
    """The digits as a run of their own: in the squashed text, with no other digit next to them,
    or in the text itself with only spaces, hyphens, line breaks, quotes, commas and brackets
    between them."""
    alone = rf"(?<!\d){digits}(?!\d)"
    spaced = r"(?<!\d)" + r"[\s\-\"',\[\]]*".join(digits) + r"(?!\d)"
    return bool(re.search(alone, squashed) or re.search(spaced, text))


def assert_not_on_disk(folder: Path, truth, *also: str) -> None:
    """No private value, and none of `also`, can be read in any file in the folder.

    Two searches. First, each value as printed, in capitals and in small letters, and an ID also
    without its spaces, in the two ways text is usually stored: UTF-8 and UTF-16. Second, each
    file read as plain text with case, spaces, line breaks and punctuation taken out, for the
    value squashed the same way, for the parts of an address, and for every name part of six
    letters or more. That finds a value stored with a line break where it wrapped, or in parts.
    """
    files = [(path, path.read_bytes()) for path in folder.rglob("*") if path.is_file()]
    assert files, f"nothing was saved in {folder}"
    texts = [(path, [(text, squash(text)) for text in _decoded(data)]) for path, data in files]
    for kind, value in [*truth.pii, *[("given", value) for value in also]]:
        forms = {value, value.upper(), value.lower(), squash(value), squash(value).upper()}
        # Short values, and short numbers above all, turn up by chance in any large file.
        forms = {form for form in forms if len(form) >= (6 if form.isdigit() else 5)}
        for form in forms:
            for stored in (form.encode(), form.encode("utf-16-le")):
                for path, data in files:
                    assert stored not in data, f"the {kind} {value!r} can be read in {path.name}"
        anywhere, numbers = _what_to_look_for(kind, value)
        for path, seen in texts:
            for piece in anywhere:
                assert not any(piece in squashed for _, squashed in seen), (
                    f"the {kind} {value!r} can be read in {path.name}, as {piece!r}"
                )
            for digits in numbers:
                assert not any(_number_in(digits, text, squashed) for text, squashed in seen), (
                    f"the {kind} {value!r} can be read in {path.name}, as {digits!r}"
                )


def stored_originals(folder: Path, sample) -> list[Path]:
    """The files that could hold this upload, sealed: every file at least as big, except the
    database and its journals."""
    return [
        path
        for path in folder.rglob("*")
        if path.is_file()
        and path.stat().st_size >= len(sample.data)
        and not _is_sqlite(path)
        and not path.name.endswith(("-wal", "-shm", "-journal"))
    ]


def pieces(data: bytes, size: int = 32, every: int = 1024) -> list[bytes]:
    """Short slices of `data`, at every `every` bytes. A blob of exactly `size` bytes (a raw key,
    an HMAC) gives one slice: the whole of it."""
    return [data[at : at + size] for at in range(0, len(data) - size + 1, every)]


# Tables that only say that something happened, and may keep the ID of a document after it has
# been erased. They hold no personal value.
AUDIT_TABLES = ("access_log", "llm_calls")


def looks_like_a_secret(text: str) -> bool:
    """Text that is a key, a fingerprint or a ciphertext written out: hex or base64 of 32 or more
    characters, with no spaces, braces or quotes, and a good mix of characters. A result stored
    as JSON, or any sentence, is not one: two documents share long stretches of those."""
    return bool(re.fullmatch(r"[A-Za-z0-9+/=_-]{32,}", text)) and len(set(text)) >= 10


def _tables_with_rows(service: Service):
    for (table,) in service.sql("SELECT name FROM sqlite_master WHERE type = 'table'"):
        if table.startswith("sqlite_"):
            continue
        columns = [row[1] for row in service.sql(f"PRAGMA table_info('{table}')")]
        yield table, columns, service.sql(f"SELECT * FROM '{table}'")


def blobs_of(service: Service, *document_ids: str) -> list[bytes]:
    """Every stored key, fingerprint or ciphertext that belongs to these documents, in any table:
    bytes, and text that `looks_like_a_secret`. The document's own ID is not one: the audit
    tables may keep it."""
    found = []
    for _, columns, rows in _tables_with_rows(service):
        if "document_id" not in columns:
            continue
        for row in rows:
            if row[columns.index("document_id")] not in document_ids:
                continue
            for value in row:
                if isinstance(value, bytes) and len(value) >= 16:
                    found.append(value)
                elif (
                    isinstance(value, str)
                    and value not in document_ids
                    and looks_like_a_secret(value)
                ):
                    found.append(value.encode())
    return found


def kept_values(service: Service, *erased_ids: str) -> list[bytes]:
    """Every value stored in a row that has nothing to do with these documents. A slice of a trace
    that is also here (say, the start of two result JSONs) shows nothing about what was erased."""
    kept = []
    for _, _, rows in _tables_with_rows(service):
        for row in rows:
            if not any(value in erased_ids for value in row):
                kept += [
                    v if isinstance(v, bytes) else str(v).encode() for v in row if v is not None
                ]
    return kept


def pieces_only_in(trace: bytes, kept: list[bytes], every: int = 256) -> list[bytes]:
    """The slices of a trace that no kept value holds."""
    return [piece for piece in pieces(trace, every=every) if not any(piece in v for v in kept)]


def rows_about(service: Service, *document_ids: str) -> list[str]:
    """The tables, other than the audit log, with any value equal to one of these IDs."""
    left = []
    for (table,) in service.sql("SELECT name FROM sqlite_master WHERE type = 'table'"):
        if table in AUDIT_TABLES or table.startswith("sqlite_"):
            continue
        if any(v in document_ids for row in service.sql(f"SELECT * FROM '{table}'") for v in row):
            left.append(table)
    return left


def assert_error(reply, *statuses: int) -> None:
    """An error reply: one of these statuses, and `{"error": "<code>"}` with nothing else, the code
    being a short word like `not_found`, never a sentence that could hold a value."""
    assert reply.status_code in statuses, (reply.status_code, reply.text[:200])
    body = reply.json()
    assert set(body) == {"error"} and re.fullmatch(r"[a-z_]+", str(body["error"])), reply.text[:200]


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


@pytest.fixture
def service(tmp_path, capfd):
    running = Service(tmp_path, capture=capfd)
    yield running
    running.close()


@dataclass
class Reading:
    sample: Sample
    seen: dict  # what a viewer sees
    restored: dict  # what a privileged user sees

    @property
    def truth(self):
        return self.sample.truth


@pytest.fixture(scope="module")
def read_once(tmp_path_factory):
    """One service for tests that only read results, so each document is processed once."""
    shared = Service(tmp_path_factory.mktemp("shared"))
    done: dict[bytes, Reading] = {}

    def read(sample: Sample) -> Reading:
        if sample.data not in done:
            # Every document goes through the finder. Skip before sending it: a skip half way
            # would leave the upload behind, and the next test's upload of it would not be new.
            if needs_ocr(sample.data):
                skip_without_ocr_models()
            skip_without_detector_models(shared.services.settings.models_folder)
            document_id = shared.send(sample)
            shared.work(document_id)
            done[sample.data] = Reading(
                sample, shared.read(document_id), shared.restore(document_id)
            )
        return done[sample.data]

    yield read
    shared.close()
