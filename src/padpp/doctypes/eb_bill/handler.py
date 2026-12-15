"""The rules for electricity bills. Stub; Task 8 fills it."""

from pathlib import Path

from padpp.doctypes.base import FieldSpec
from padpp.models import DocType, Sensitivity


class EbBill:
    doc_type = DocType.EB_BILL
    base_sensitivity = Sensitivity.CONFIDENTIAL
    keywords: dict[str, int] = {}
    fields: tuple[FieldSpec, ...] = ()
    uses_llm = True

    def __init__(self, boards: Path | None = None):
        pass

    def extract(self, doc):
        raise NotImplementedError

    def check(self, fields):
        raise NotImplementedError

    def sections(self, doc, missing):
        raise NotImplementedError

    def not_charged(self, fields):
        raise NotImplementedError
