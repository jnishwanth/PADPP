"""Every layer of personal-data detection, and what happens when they disagree.

Presidio runs the detectors (`detectors/presidio_engine.py`). This file settles the overlaps,
adds the safety net for long numbers and codes, and builds the finder from `config/tools.yaml`.
We hide anything that any layer finds. Two layers rarely agree on where a value starts and
ends, so findings that overlap are hidden as one stretch, and the stretch takes the kind of
the most specific layer: IDs, then values the rules read, then context, then names.
"""

from dataclasses import dataclass
from pathlib import Path

from padpp.languages import available_languages
from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Detector, DetectorFailed, Rank
from padpp.privacy.detectors.known import KnownValues
from padpp.privacy.detectors.presidio_engine import analyze, build_engine
from padpp.privacy.leftovers import find_leftovers

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config"


@dataclass
class _Piece:
    kind: Kind
    start: int
    end: int
    score: float
    rank: Rank


class PiiFinder:
    """`ready` is False when a model the service needs is missing. The finder still finds what
    its other layers can, but the service then sends nothing to an LLM."""

    def __init__(self, detectors: list[Detector], ready: bool = True):
        self.detectors = list(detectors)
        self.ready = ready
        self.languages = available_languages()
        self._rank = {d.name: d.rank for d in self.detectors}
        self._engine = build_engine(self.detectors, self.languages)

    def find(
        self,
        text: str,
        language: str = "en",
        known: list[tuple[Kind, str]] = (),
        allowed: frozenset[str] = frozenset(),
    ) -> list[Finding]:
        """The stretches of the text to hide, in order, with no two overlapping.

        `known` are values the rules already read, hidden wherever the text prints them.
        `allowed` are the digits of the dates and amounts the rules recognised, which are not
        hidden as unexplained numbers.
        """
        language = language if language in self.languages else "en"
        extra = [KnownValues(list(known))] if known else []
        ranks = {**self._rank, **{d.name: d.rank for d in extra}}
        try:
            # Presidio refuses to run with nothing to run.
            results = (
                analyze(self._engine, text, language, extra) if self.detectors or extra else []
            )
        except DetectorFailed:
            raise
        except Exception:  # noqa: BLE001  Presidio's own message may quote the text
            raise DetectorFailed("the Presidio engine failed") from None
        pieces = [_Piece(kind, s, e, score, ranks[name]) for name, kind, s, e, score in results]
        covered = bytearray(len(text))
        for piece in pieces:
            covered[piece.start : piece.end] = b"\1" * (piece.end - piece.start)
        pieces += [
            _Piece(f.kind, f.start, f.end, f.score, Rank.LEFTOVER)
            for f in find_leftovers(text, covered, allowed)
        ]
        return _settle(pieces)


def _kind_order(piece: _Piece) -> tuple:
    # A PIN code inside an address is part of the address, so it never gives the stretch its kind.
    rank = Rank.LEFTOVER if piece.kind is Kind.PINCODE else piece.rank
    return (rank, -(piece.end - piece.start), -piece.score)


def _settle(pieces: list[_Piece]) -> list[Finding]:
    """Join the pieces that overlap or touch. Each stretch keeps the kind of its best piece."""
    groups: list[list[_Piece]] = []
    for piece in sorted(pieces, key=lambda p: (p.start, p.end)):
        if groups and piece.start <= max(p.end for p in groups[-1]):
            groups[-1].append(piece)
        else:
            groups.append([piece])
    settled = []
    for group in groups:
        best = min(group, key=_kind_order)
        layer = Source.local_model if best.rank is Rank.NAME else Source.deterministic
        settled.append(
            Finding(
                best.kind,
                min(p.start for p in group),
                max(p.end for p in group),
                layer,
                best.score,
            )
        )
    return settled


__all__ = ["DetectorFailed", "PiiFinder"]
