"""Lines that belong together on a page, found by where their words sit. Stub."""

from dataclasses import dataclass

from padpp.models import Page


@dataclass(frozen=True)
class Segment:
    text: str
    start: int
    end: int
    box: tuple[float, float, float, float]
    confidence: float


def lines_below(page: Page, start: int, end: int, left_only: bool = False) -> list[Segment]:
    raise NotImplementedError
