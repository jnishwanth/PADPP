"""Every layer of personal-data detection, and what happens when they disagree.

Each detector is run on the text, and every finding is kept: nothing is dropped because another
layer scored the same stretch higher. This file then settles the overlaps, adds the safety net
for long numbers and codes, and builds the finder from `config/tools.yaml`.
We hide anything that any layer finds. Two layers rarely agree on where a value starts and
ends, so findings that overlap are hidden as one stretch, and the stretch takes the kind of
the most specific layer: IDs, then values the rules read, then context, then names.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from padpp.languages import available_languages
from padpp.logs import log_event
from padpp.models import Finding, Kind, Source
from padpp.privacy.citations import Citations
from padpp.privacy.detectors.base import Detector, DetectorFailed, Rank
from padpp.privacy.detectors.chitragupta_names import ChitraguptaNames, load_chitragupta
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.gliner_names import GlinerNames, load_gliner
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.detectors.known import KnownValues
from padpp.privacy.leftovers import find_leftovers
from padpp.privacy.not_names import NotNames, board_words
from padpp.privacy.offices import Offices
from padpp.setup_models import CHITRAGUPTA_FOLDER, DONE, GLINER_FOLDER

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config"


def _every_finding(
    detectors: list[Detector], text: str, language: str
) -> list[tuple[str, Kind, int, int, float]]:
    """Every finding of every detector, as (detector name, kind, start, end, score). A detector
    that fails stops the search: the text is not fully searched, so nothing may be sent. Its
    error's message is not kept, because it may quote the text."""
    found = []
    for detector in detectors:
        try:
            items = detector.find(text, language)
        except Exception:  # noqa: BLE001  any failure, and none of its message
            raise DetectorFailed(f"detector {detector.name} failed") from None
        found += [(detector.name, item.kind, item.start, item.end, item.score) for item in items]
    return found


def read_id_order(config: Path) -> list[Kind]:
    """The kinds of ID in order of sensitivity, from `id_kind_order` of config/tools.yaml."""
    names = yaml.safe_load((Path(config) / "tools.yaml").read_text("utf-8"))["id_kind_order"]
    return [Kind(name) for name in names]


@dataclass
class _Piece:
    kind: Kind
    start: int
    end: int
    score: float
    rank: Rank


class PiiFinder:
    """`ready` is True only when every detector named in `required` is among the detectors. A
    finder built with nothing required is not ready: the answer to "may an LLM be called?" is
    no until someone has said what must be here. A finder that is not ready still finds what
    its other layers can, but the service then sends nothing to an LLM."""

    def __init__(
        self,
        detectors: list[Detector],
        required: Sequence[str] = (),
        languages: Path | None = None,
        id_order: Sequence[Kind] | None = None,
        boards: frozenset[str] = frozenset(),
    ):
        """`boards` are the words of the boards' names, which are not people either."""
        self.detectors = list(detectors)
        self.required = tuple(required)
        self.languages = available_languages(languages)
        # Most sensitive first. A kind not listed comes after every listed one.
        order = read_id_order(DEFAULT_CONFIG) if id_order is None else list(id_order)
        self._id_order = {kind: place for place, kind in enumerate(order)}
        self._rank = {d.name: d.rank for d in self.detectors}
        self._forced_off = False
        self._not_names = NotNames(languages, boards)
        self._offices = Offices(languages)
        self._citations = Citations(languages)

    @property
    def ready(self) -> bool:
        held = {d.name for d in self.detectors}
        return (
            not self._forced_off
            and bool(self.required)
            and all(name in held for name in self.required)
        )

    @ready.setter
    def ready(self, value: bool) -> None:
        """Only False is accepted: a finder can be taken out of use, never declared fit."""
        if value is not False:
            raise ValueError("ready can only be set to False")
        self._forced_off = True

    def find(
        self,
        text: str,
        language: str = "en",
        known: list[tuple[Kind, str]] = (),
        allowed: frozenset[str] = frozenset(),
        offices_public: bool = False,
    ) -> list[Finding]:
        """The stretches of the text to hide, in order, with no two overlapping.

        `known` are values the rules already read, hidden wherever the text prints them.
        `allowed` are the digits of the dates and amounts the rules recognised, which are not
        hidden as unexplained numbers. `offices_public` is True for a document whose type prints
        the address of the office that issued it (a notice): a model's address naming an office
        is then let go.
        """
        language = language if language in self.languages else "en"
        extra = [KnownValues(list(known))] if known else []
        ranks = {**self._rank, **{d.name: d.rank for d in extra}}
        results = _every_finding([*self.detectors, *extra], text, language)
        pieces = []
        for name, kind, start, end, score in results:
            if kind is Kind.PERSON and ranks[name] is Rank.NAME:
                # A model's guess at a person, without the labels and roles at its ends.
                cut = self._not_names.trim(text[start:end], language)
                if cut is None:
                    continue
                start, end = start + cut[0], start + cut[1]
            elif (
                kind is Kind.ADDRESS
                and ranks[name] is Rank.NAME
                and offices_public
                and self._offices.named_in(text[start:end], language)
            ):
                # The address of the office that issued a notice, which is public.
                continue
            elif (
                kind is Kind.NUMBER
                and ranks[name] is Rank.NAME
                and self._citations.cited(text, start, end, language)
            ):
                # "16 of 1908" in "Central Act 16 of 1908": a law, not a person's number.
                continue
            pieces.append(_Piece(kind, start, end, score, ranks[name]))
        covered = bytearray(len(text))
        for piece in pieces:
            covered[piece.start : piece.end] = b"\1" * (piece.end - piece.start)
        pieces += [
            _Piece(f.kind, f.start, f.end, f.score, Rank.LEFTOVER)
            for f in find_leftovers(text, covered, allowed)
        ]
        return _settle(pieces, self._id_order)


def _kind_order(piece: _Piece, id_order: dict[Kind, int]) -> tuple:
    # A PIN code inside an address is part of the address, so it never gives the stretch its kind.
    if piece.kind is Kind.PINCODE:
        return (Rank.LEFTOVER, 0, piece.rank, -(piece.end - piece.start), -piece.score)
    # A piece of an ID kind is an ID whichever layer found it (a model finds Aadhaar numbers too),
    # and the most sensitive kind wins, not the longest: an Aadhaar next to a phone number is an
    # Aadhaar. Other layers keep the longest. Between equals the lower layer wins, so a number
    # that the ID rules also found is theirs.
    if piece.kind in id_order:
        return (Rank.ID, id_order[piece.kind], piece.rank, -(piece.end - piece.start), -piece.score)
    return (piece.rank, 0, piece.rank, -(piece.end - piece.start), -piece.score)


def _settle(pieces: list[_Piece], id_order: dict[Kind, int]) -> list[Finding]:
    """Join the pieces that overlap or touch. Each stretch keeps the kind of its best piece."""
    groups: list[list[_Piece]] = []
    for piece in sorted(pieces, key=lambda p: (p.start, p.end)):
        if groups and piece.start <= max(p.end for p in groups[-1]):
            groups[-1].append(piece)
        else:
            groups.append([piece])
    settled = []
    for group in groups:
        best = min(group, key=lambda piece: _kind_order(piece, id_order))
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


# Each detector config/tools.yaml may name: its folder in models/ and how to load it. Written
# out, so that the file cannot make us run anything else. A loser of a benchmark is not here.
MODEL_DETECTORS = {
    "gliner": (GLINER_FOLDER, lambda models: GlinerNames(load_gliner(models))),
    "chitragupta": (CHITRAGUPTA_FOLDER, lambda models: ChitraguptaNames(load_chitragupta(models))),
}


# Model detectors that loaded, by models folder and name. Each is 3 to 4 GB, and a service with a
# config folder of its own (every test makes one) must not load another copy. Only the cheap,
# config-dependent layers are built again. A model that failed is not kept, so it is tried again.
_MODELS: dict[tuple[Path, str], Detector] = {}


def _model_detector(models: Path, name: str) -> Detector | None:
    key = (Path(models).resolve(), name)
    if key not in _MODELS:
        folder, load = MODEL_DETECTORS[name]
        if not (Path(models) / folder / DONE).exists():
            log_event("detector_unavailable", "warning", error=name)
            return None
        try:
            _MODELS[key] = load(Path(models))
        except Exception:  # noqa: BLE001  the library's message is not logged
            log_event("detector_unavailable", "warning", error=name)
            return None
    return _MODELS[key]


def build_finder(models: Path, config: Path = DEFAULT_CONFIG) -> PiiFinder:
    """The ID rules and the context rules, which need nothing, and the model detectors named in
    `pii_detectors` of config/tools.yaml, which are loaded from `models`. The finder is `ready`
    only if every model the file names loaded, and the file names at least one."""
    names = yaml.safe_load((Path(config) / "tools.yaml").read_text("utf-8"))["pii_detectors"]
    # The words come from the config folder the service was given, not from the one beside the code.
    words = Path(config) / "languages"
    detectors: list[Detector] = [IdShapes(words), ContextDetector(words)]
    for name in names:
        if name not in MODEL_DETECTORS:
            raise ValueError("pii_detectors names a detector we do not have")
        model = _model_detector(models, name)
        if model is not None:
            detectors.append(model)
    # What must be here is what the file names, not what happened to load. A file that names no
    # model requires nothing, and a finder that requires nothing is not ready.
    return PiiFinder(
        detectors,
        required=list(names),
        languages=words,
        id_order=read_id_order(config),
        boards=board_words(Path(config) / "boards"),
    )
