"""What to do with each kind of value at each sensitivity level, read from config/redaction.yaml.

Two things are decided per kind and level: what an LLM is given and what our output shows.
Each is `token` (<PERSON_1>), `mask` (XXXX-XXXX-1094) or `remove`. A third, `vault`, says
whether the vault keeps the value `full` or only `mask`ed.
A kind or level the file does not cover falls back to the strictest answer, never to the value.
"""

import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

from padpp.models import Kind, Sensitivity

HOWS = ("token", "mask", "remove")
VAULT_HOWS = ("full", "mask")


class RulesFileError(ValueError):
    """redaction.yaml is wrong. The message names the setting, never a value from the file."""


@dataclass(frozen=True)
class Rule:
    llm: str
    output: str
    vault: str = "mask"  # an unset rule keeps less, never more


STRICTEST = Rule(llm="remove", output="remove", vault="mask")

# Kinds whose mask keeps the end of the number so a person can tell two apart. Everything
# else (names, addresses, emails, amounts) is masked whole, because even its last four
# letters or its length would tell too much.
_ENDS_SHOWN = {
    Kind.AADHAAR,
    Kind.PAN,
    Kind.GSTIN,
    Kind.IFSC,
    Kind.PHONE,
    Kind.PINCODE,
    Kind.CONSUMER_NO,
    Kind.METER_NO,
    Kind.SURVEY_NO,
    Kind.PLOT_NO,
    Kind.NUMBER,
    Kind.CODE,
}
SHOWN = 4
AADHAAR_DIGITS = 12
# A short value shows nothing: four of five characters would be nearly all of it.
MIN_TO_SHOW = 8


def _alnum(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", value) if c.isalnum())


class RedactionRules:
    def __init__(self, rules: dict[tuple[Kind, Sensitivity], Rule]):
        self._rules = rules

    @classmethod
    def load(cls, path: Path) -> "RedactionRules":
        with Path(path).open(encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
        if not isinstance(data, dict):
            raise RulesFileError("redaction.yaml must map each kind to its levels")
        rules: dict[tuple[Kind, Sensitivity], Rule] = {}
        for kind_name, levels in data.items():
            try:
                kind = Kind(kind_name)
            except ValueError:
                raise RulesFileError("redaction.yaml has a kind that does not exist") from None
            if not isinstance(levels, dict):
                raise RulesFileError(f"redaction.yaml: {kind.value} must map each level to a rule")
            for level_name, how in levels.items():
                try:
                    level = Sensitivity[level_name]
                except KeyError:
                    raise RulesFileError(
                        f"redaction.yaml: {kind.value} has an unknown level"
                    ) from None
                rules[kind, level] = cls._rule(kind, level, how)
        return cls(rules)

    @staticmethod
    def _rule(kind: Kind, level: Sensitivity, how: object) -> Rule:
        where = f"redaction.yaml: {kind.value} {level.name}"
        if not isinstance(how, dict):
            raise RulesFileError(f"{where} must be a mapping")
        # The messages name the setting, never the text found in the file.
        values = {"llm": STRICTEST.llm, "output": STRICTEST.output, "vault": STRICTEST.vault}
        allowed = {"llm": HOWS, "output": HOWS, "vault": VAULT_HOWS}
        for name, value in how.items():
            if name not in allowed:
                raise RulesFileError(f"{where} has a setting that does not exist")
            if value not in allowed[name]:
                raise RulesFileError(f"{where}: {name} has a value that is not allowed")
            values[name] = value
        # A level that says nothing about the vault keeps the value in full, as the file
        # intends for names and numbers. Only a missing level is fully strict.
        if "vault" not in how:
            values["vault"] = "full"
        return Rule(**values)

    def rule(self, kind: Kind, sensitivity: Sensitivity) -> Rule:
        return self._rules.get((kind, sensitivity), STRICTEST)

    @staticmethod
    def mask(kind: Kind, value: str) -> str:
        """Hide a value. Aadhaar is XXXX-XXXX-1094 and PAN is XXXXX5678X, as shown to people."""
        chars = _alnum(value)
        if kind == Kind.AADHAAR:
            digits = "".join(c for c in chars if c.isdigit())
            # Anything short of 12 digits is a misread or a fragment: show none of it.
            last = digits[-SHOWN:] if len(digits) == AADHAAR_DIGITS else "XXXX"
            return f"XXXX-XXXX-{last}"
        if kind == Kind.PAN and len(chars) == 10:
            return f"XXXXX{chars[5:9]}X"
        if kind not in _ENDS_SHOWN:
            return "XXXX"
        if len(chars) < MIN_TO_SHOW:
            return "X" * len(chars)
        return "X" * (len(chars) - SHOWN) + chars[-SHOWN:]
