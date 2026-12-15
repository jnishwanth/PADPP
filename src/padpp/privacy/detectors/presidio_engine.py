"""Presidio runs every detector. Ours join it through one small adapter.

Presidio's own engine would load a spaCy model for itself, and download one if none is
installed. That cannot happen here: this engine has no NLP model (`NoOpNlpEngine`) and no
built-in recognizers, so no built-in Aadhaar or PAN detector either. spaCy runs as one more of
our detectors (`spacy_names.py`), loaded from the models folder.
"""

import warnings

# Presidio imports GLiNER and torch, which warn that part of torch is deprecated. The warning
# says nothing about our text, and the test suite turns every warning into an error.
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from presidio_analyzer import (
        AnalyzerEngine,
        EntityRecognizer,
        RecognizerRegistry,
        RecognizerResult,
    )
    from presidio_analyzer.nlp_engine import NoOpNlpEngine

from padpp.models import Kind
from padpp.privacy.detectors.base import Detector, DetectorFailed, quiet_libraries

ENTITIES = [kind.value for kind in Kind]
SEPARATOR = "|"


class DetectorRecognizer(EntityRecognizer):
    """Lets Presidio call one of our detectors as if it were one of its own recognizers."""

    def __init__(self, detector: Detector, language: str):
        self.detector = detector
        super().__init__(
            supported_entities=ENTITIES, name=detector.name, supported_language=language
        )

    def load(self) -> None:
        """Nothing to load: the detector comes with its model."""

    def analyze(self, text, entities, nlp_artifacts=None) -> list[RecognizerResult]:
        try:
            found = self.detector.find(text, self.supported_language)
        except Exception:  # noqa: BLE001  any failure, and none of its message
            raise DetectorFailed(f"detector {self.name} failed") from None
        return [
            RecognizerResult(
                # Presidio drops a result inside another of the same type with an equal or higher
                # score, whichever recognizer it came from. That would let one detector's score
                # cancel another's piece, and with it the layer. So each detector's results have a
                # type of their own, and `analyze` below turns it back into the kind.
                entity_type=f"{self.name}{SEPARATOR}{item.kind.value}",
                start=item.start,
                end=item.end,
                # Presidio drops a result whose score is zero.
                score=max(item.score, 0.01),
                recognition_metadata={RecognizerResult.RECOGNIZER_NAME_KEY: self.name},
            )
            for item in found
        ]


def build_engine(detectors: list[Detector], languages: list[str]) -> AnalyzerEngine:
    quiet_libraries()
    registry = RecognizerRegistry(
        recognizers=[DetectorRecognizer(d, language) for d in detectors for language in languages],
        supported_languages=languages,
    )
    nlp = NoOpNlpEngine([{"lang_code": language, "model_name": "none"} for language in languages])
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=languages)


def analyze(
    engine: AnalyzerEngine, text: str, language: str, extra: list[Detector]
) -> list[tuple[str, Kind, int, int, float]]:
    """Every finding as (detector name, kind, start, end, score). `extra` are detectors for
    this one text only, such as the values the rules read from it."""
    results = engine.analyze(
        text=text,
        language=language,
        ad_hoc_recognizers=[DetectorRecognizer(d, language) for d in extra],
    )
    return [
        (
            result.recognition_metadata[RecognizerResult.RECOGNIZER_NAME_KEY],
            Kind(result.entity_type.rsplit(SEPARATOR, 1)[1]),
            result.start,
            result.end,
            result.score,
        )
        for result in results
    ]
