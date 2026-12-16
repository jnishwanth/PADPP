"""Logging that is built to keep a personal value out.

Every log line is one JSON object on standard error. A line may have only the fields in
`FIELDS`: there is no field for a message, a file name or a value, and that is the protection.
On top of that, each value must be a number, true, false, null or a short code with no spaces,
which refuses a sentence or an exception's message. It does not refuse a single word: one name,
or an ID written without spaces, would pass the pattern. So what is passed to `log_event` must
be a code, an ID of ours, a type name or a number, and a test per caller keeps it so. A refusal
raises an error that names the field and never shows the value.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime

# The only fields a line may have. The requirement test OBS-1 holds the same list.
FIELDS = frozenset(
    {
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
        "source",
        "effect",
    }
)
LEVELS = frozenset({"debug", "info", "warning", "error"})
# A code: letters, digits and a few signs, with no space. "/documents/{document_id}" is one.
_CODE = re.compile(r"[\w.:+\-/{}]{0,100}")


def log_event(event: str, level: str = "info", **fields: object) -> None:
    """Write one line. Raises ValueError for a field or value that is not allowed."""
    if level not in LEVELS:
        raise ValueError("log level is not one of the allowed words")
    _check("event", event)
    for name, value in fields.items():
        if name not in FIELDS or name in ("at", "level", "event"):
            raise ValueError(f"log field {name!r} is not allowed")  # a field name, not a value
        _check(name, value)
    line = {"at": _now(), "level": level, "event": event, **fields}
    # Looked up at each call, not once, so a test or a wrapper that replaces stderr is heard.
    print(json.dumps(line, ensure_ascii=True), file=sys.stderr, flush=True)


def _check(name: str, value: object) -> None:
    if value is None or isinstance(value, bool | int | float):
        return
    if isinstance(value, str) and _CODE.fullmatch(value):
        return
    # Never the value: it is what this check exists to keep out of the log.
    raise ValueError(f"log field {name!r} must be a number or a short code")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class _Library(logging.Handler):
    """Turns what a library logs into one JSON line with no message.

    A library's message may quote a document, so only the level and the kind of error are kept.
    """

    def emit(self, record: logging.LogRecord) -> None:
        level = record.levelname.lower()
        extra = {}
        if record.exc_info and record.exc_info[0] is not None:
            extra["error"] = record.exc_info[0].__name__
        try:
            log_event("library_log", level if level in LEVELS else "warning", **extra)
        except ValueError:
            pass  # an odd class name is no reason to stop the service


def setup() -> logging.Handler:
    """Send everything the libraries log, and every warning, through `log_event`. Returns the
    handler, so that a test can take it out again."""
    handler = _Library(level=logging.WARNING)
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    logging.captureWarnings(True)
    return handler
