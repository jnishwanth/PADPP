"""What every document type's rules share. Stub; Task 8 fills it."""

from dataclasses import dataclass
from typing import Literal

from padpp.models import Kind


@dataclass(frozen=True)
class FieldSpec:
    name: str
    value_type: Literal["text", "date", "amount", "int"]
    required: bool = True
    kind: Kind | None = None
    shape: str | None = None

    def read(self, raw: str, language: str = "en") -> object | None:
        raise NotImplementedError


def parse_value(value_type: str, raw: str, language: str = "en") -> object | None:
    raise NotImplementedError
