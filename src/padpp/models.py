"""The plain data shared by the whole service. Later tasks add to this file."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class DocType(StrEnum):
    EB_BILL = "EB_BILL"
    SALE_DEED = "SALE_DEED"
    STRUCTURED_DATA = "STRUCTURED_DATA"
    PUBLIC_NOTICE = "PUBLIC_NOTICE"
    UNKNOWN = "UNKNOWN"


class Sensitivity(IntEnum):
    """Ordered, so `max()` of two levels is the stricter one. Write it with `str(level)`, which gives the name, not the number."""

    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2
    RESTRICTED = 3

    def __str__(self) -> str:
        # An IntEnum prints as its number. The reply and the database show the name.
        return self.name

    def __format__(self, spec: str) -> str:
        return format(self.name, spec)

    @classmethod
    def from_name(cls, name: str) -> "Sensitivity":
        """The level written by `str()`. An unknown name raises ValueError."""
        try:
            return cls[name]
        except KeyError:
            raise ValueError("unknown sensitivity level") from None


class Kind(StrEnum):
    PERSON = "PERSON"
    ADDRESS = "ADDRESS"
    PLACE = "PLACE"
    AADHAAR = "AADHAAR"
    PAN = "PAN"
    GSTIN = "GSTIN"
    IFSC = "IFSC"
    PHONE = "PHONE"
    EMAIL = "EMAIL"
    PINCODE = "PINCODE"
    CONSUMER_NO = "CONSUMER_NO"
    METER_NO = "METER_NO"
    SURVEY_NO = "SURVEY_NO"
    PLOT_NO = "PLOT_NO"
    EXTENT = "EXTENT"
    AMOUNT = "AMOUNT"
    NUMBER = "NUMBER"
    CODE = "CODE"


class Source(StrEnum):
    """Which part of the service produced a value."""

    deterministic = "deterministic"
    ocr_rule = "ocr_rule"
    llm = "llm"
    local_model = "local_model"


@dataclass(frozen=True)
class Finding:
    """One personal value found in a text: where it sits, what it is, who found it, how sure."""

    kind: Kind
    start: int
    end: int
    layer: Source
    score: float
