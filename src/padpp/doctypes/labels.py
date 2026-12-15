"""Find a label on a page and read its value. Stub; Task 8 fills it."""

from collections.abc import Callable
from dataclasses import dataclass

from padpp.models import Page


@dataclass(frozen=True)
class LabelHit:
    raw: str
    start: int
    end: int
    confidence: float
    label: str = ""
    deducted: bool = False


def find_labelled(
    page: Page, labels: list[str], accept: Callable[[str], bool] | None = None
) -> LabelHit | None:
    raise NotImplementedError
