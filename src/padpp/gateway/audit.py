"""A record of every LLM call, sent or blocked, in the database and in the log.

A row holds what the brief asks for and nothing more: no prompt, no reply, no value. The prompt
is kept only as its SHA-256 hash, so that a call can be matched with a provider's own records.
A blocked prompt was never sent, so it has no hash: a hash of a text that holds a personal value
could be used to check a guess of that value.
"""

from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from padpp.logs import log_event
from padpp.storage.db import Database


@dataclass(frozen=True)
class Call:
    document_id: str
    model: str | None  # the provider's name; None when the policy allowed none
    zone: str | None
    policy: str  # as in confidential_cleaned_text
    prompt_hash: str | None
    input_tokens: int
    output_tokens: int
    ms: int
    outcome: str


class Audit:
    def __init__(self, db: Database, clock: Callable[[], datetime]):
        self._db = db
        self._clock = clock

    def record(self, call: Call) -> None:
        row = {**asdict(call), "at": _stamp(self._clock())}
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                f"INSERT INTO llm_calls ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                [str(value) if field == "outcome" else value for field, value in row.items()],
            )
        log_event("llm_call", **{field: value for field, value in asdict(call).items()})


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
