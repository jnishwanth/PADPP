"""What the gateway's tests share: clean texts made to order, a request, a spy LLM, a gateway.

`clean_text` builds a CleanText directly with the cleaning code's key. Going through the finder
would test the finder too; here the text must hold exactly what each test says, including a
value the detectors "missed". The key is used only in tests: no file in src/ outside privacy/
may name it (tests/privacy/test_cleaner.py reads them all to be sure).
"""

import json
from contextlib import closing
from datetime import UTC, datetime

import pytest

from padpp.doctypes.base import FieldSpec
from padpp.models import Kind, Sensitivity
from padpp.privacy.clean_text import _MINT, CleanText
from tests.plugin import REPO

TARIFF = (FieldSpec("tariff_category", "text"),)
TEXT = "Tariff LT-1 Domestic. Owner <PERSON_1>."


def clean_text(
    text: str = TEXT,
    originals: dict | None = None,
    allowed=(),
    confirmed_public: bool = False,
    spellings: dict | None = None,
) -> CleanText:
    """A genuine CleanText holding exactly this. Its tokens are the keys of `originals`."""
    originals = (
        originals if originals is not None else {"<PERSON_1>": (Kind.PERSON, "Murugan Selvaraj")}
    )
    return CleanText(
        text,
        frozenset(originals),
        frozenset(allowed),
        confirmed_public,
        originals,
        spellings,
        _mint=_MINT,
    )


def request(
    text=None,
    sensitivity: Sensitivity = Sensitivity.CONFIDENTIAL,
    fields: tuple[FieldSpec, ...] = TARIFF,
    task: str = "fill",
    document_id: str = "doc-1",
):
    from padpp.gateway.gateway import GapRequest

    return GapRequest(
        document_id, sensitivity, fields, clean_text() if text is None else text, task
    )


class Spy:
    """An LLM that writes down what it is sent. `reply` is what it answers: text, or a dict
    sent as JSON, or None for null in every field it was asked for. `replies`, if any, are
    answered first, one per call. `error` makes it raise that instead."""

    def __init__(self, zone: str, name: str | None = None):
        self.name = name or f"{zone}-spy"
        self.zone = zone
        self.prompts: list[str] = []
        self.schemas: list[dict] = []
        self.timeouts: list[float] = []
        self.reply: str | dict | None = None
        self.replies: list[str | dict | None] = []
        self.error: BaseException | None = None

    def complete(self, prompt: str, schema: dict, timeout: float):
        from padpp.gateway.providers.base import Reply

        self.prompts.append(prompt)
        self.schemas.append(schema)
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        answer = self.replies.pop(0) if self.replies else self.reply
        if answer is None:
            answer = dict.fromkeys(schema["properties"])
        words = answer if isinstance(answer, str) else json.dumps(answer)
        return Reply(words, 11, 7)


@pytest.fixture
def external_spy():
    return Spy("external")


@pytest.fixture
def local_spy():
    return Spy("local")


@pytest.fixture
def spy(external_spy):
    """The LLM the default gateway asks: an external one, as a bill at CONFIDENTIAL is."""
    return external_spy


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def audit(db):
    from padpp.gateway.audit import Audit

    return Audit(db, lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))


@pytest.fixture
def policy():
    from padpp.gateway.policy import load_policy

    return load_policy(REPO / "config" / "policy.yaml")


@pytest.fixture
def make_gateway(policy, audit, sleeps):
    """A gateway with these providers, the real policy, an audit on a temp database, and a
    sleep that only writes down how long it was asked to wait."""
    from padpp.gateway.gateway import LlmGateway

    def make(*providers):
        return LlmGateway(policy, providers, audit, sleep=sleeps.append)

    return make


@pytest.fixture
def gateway(make_gateway, external_spy):
    """Only an external LLM is set up, so a document that may not go out has nowhere to go."""
    return make_gateway(external_spy)


@pytest.fixture
def audit_rows(db):
    def rows() -> list[dict]:
        with closing(db.connect()) as conn:
            conn.row_factory = lambda cursor, row: {
                column[0]: value for column, value in zip(cursor.description, row, strict=True)
            }
            return conn.execute("SELECT * FROM llm_calls ORDER BY rowid").fetchall()

    return rows
