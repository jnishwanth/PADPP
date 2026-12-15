"""The policy: which zone of LLM may see a document at each level, and in what form.

It is read from config/policy.yaml when the service starts, and a file that is wrong in any way
stops the start. A level that is not in the file would otherwise have no rule, and guessing one
could send a deed out.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from padpp.models import Sensitivity

ZONES = ("local", "external")
FORMS = ("raw", "cleaned")


class PolicyError(ValueError):
    """config/policy.yaml is missing a level or has a value nobody knows."""


@dataclass(frozen=True)
class Decision:
    """`name` says the level and the form of the text, as in `confidential_cleaned_text`.
    `zone` is the zone to ask, or None when no LLM may be asked."""

    name: str
    zone: str | None


@dataclass(frozen=True)
class _Rule:
    zones: tuple[str, ...]
    raw: bool


class Policy:
    def __init__(self, rules: dict[Sensitivity, _Rule]):
        self._rules = rules

    def zones(self, level: Sensitivity) -> tuple[str, ...]:
        return self._rules[level].zones

    def allows_raw(self, level: Sensitivity) -> bool:
        return self._rules[level].raw

    def decide(self, level: Sensitivity, raw: bool, available: Iterable[str]) -> Decision:
        """Where a text at this level may go. `raw` is True for text sent as it is (confirmed
        public). `available` are the zones that have a provider set up."""
        rule = self._rules[Sensitivity(level)]
        name = f"{Sensitivity(level).name.lower()}_{'raw' if raw else 'cleaned'}_text"
        if raw and not rule.raw:
            return Decision(name, None)
        here = set(available)
        # The first allowed zone that is set up. Never one the level does not list.
        return Decision(name, next((zone for zone in rule.zones if zone in here), None))


def load_policy(path: Path) -> Policy:
    try:
        data = yaml.safe_load(Path(path).read_text("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        raise PolicyError("policy.yaml is not valid YAML") from None
    if not isinstance(data, dict):
        raise PolicyError("policy.yaml must be a table of levels")
    names = {level.name for level in Sensitivity}
    if set(data) != names:
        raise PolicyError("policy.yaml must have exactly the levels " + ", ".join(sorted(names)))
    return Policy({Sensitivity.from_name(name): _rule(name, rule) for name, rule in data.items()})


def _rule(level: str, rule: object) -> _Rule:
    if not isinstance(rule, dict) or set(rule) != {"zones", "text"}:
        raise PolicyError(f"policy.yaml: {level} needs zones and text, and nothing else")
    zones, form = rule["zones"], rule["text"]
    if not isinstance(zones, list) or any(zone not in ZONES for zone in zones):
        raise PolicyError(f"policy.yaml: {level} zones must be a list of {', '.join(ZONES)}")
    if len(set(zones)) != len(zones):
        raise PolicyError(f"policy.yaml: {level} names a zone twice")
    if form not in FORMS:
        raise PolicyError(f"policy.yaml: {level} text must be one of {', '.join(FORMS)}")
    return _Rule(tuple(zones), form == "raw")
