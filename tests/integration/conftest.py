"""The whole pipeline with two spy LLMs, for the proof that no personal value reaches an LLM.

No detector model is loaded. The finder is the two layers that need none (ID shapes and context
words), with what the rules read hidden as known values, and the gateway's last scan behind them.
So these tests hold on any machine. With the real models the finder finds more, never less: the
with-models suite runs the same requirement tests in tests/acceptance/.
"""

import json

import pytest

from padpp.pipeline import Pipeline
from padpp.results import Result
from tests.privacy.conftest import models  # noqa: F401  a fixture: skips without the models


class Spies:
    """Both zones' LLMs, writing down into one record. `answer` is what they reply: a dict of
    answers (null for every other field asked), or a function of the prompt that gives one.
    `fail = True` makes them unreachable."""

    def __init__(self):
        self.prompts: list[str] = []
        self.schemas: list[dict] = []
        self.zones: list[str] = []
        self.answer = None
        self.fail = False

    def provider(self, zone: str) -> "Spy":
        return Spy(zone, self)


class Spy:
    def __init__(self, zone: str, record: Spies):
        self.name = f"{zone}-spy"
        self.zone = zone
        self._record = record

    def complete(self, prompt: str, schema: dict, timeout: float):
        from padpp.gateway.providers.base import Reply

        record = self._record
        record.prompts.append(prompt)
        record.schemas.append(schema)
        record.zones.append(self.zone)
        if record.fail:
            raise ConnectionError("the spy is down")
        answer = record.answer(prompt) if callable(record.answer) else record.answer
        return Reply(json.dumps(dict.fromkeys(schema["properties"]) | (answer or {})), 10, 5)


class System:
    """The service's pieces, driven without the web: upload, then the pipeline."""

    def __init__(self, services, spies: Spies, patch: pytest.MonkeyPatch):
        self.services = services
        self.spy = spies
        self._patch = patch

    @property
    def finder(self):
        return self.services.finder

    def process(self, data: bytes, name: str = "document.pdf") -> Result:
        from padpp.api.uploads import accept

        document_id = accept(self.services, data, name).document_id
        return Pipeline(self.services).process(document_id)

    def forget_rule_results(self, *names: str, keep_personal: bool = False) -> None:
        """Every rule finds nothing, or only the fields named are forgotten, so that the LLM is
        asked as much as possible. As `forget_rule_results` in tests/acceptance/conftest.py.
        `keep_personal` keeps what the rules read for the personal fields (those with a kind),
        which the finder then hides wherever the text prints them, as known values."""
        from padpp.doctypes import HANDLERS
        from padpp.models import Field, Source

        for kind in {type(handler) for handler in HANDLERS.values()}:
            rules = kind.extract

            def forgetful(this, doc, rules=rules):
                empty = {
                    spec.name: Field(None, 0.0, Source.deterministic, spec.kind)
                    for spec in this.fields
                    if not (keep_personal and spec.kind is not None)
                }
                if not names:
                    return rules(this, doc) | empty
                return rules(this, doc) | {name: empty[name] for name in names if name in empty}

            self._patch.setattr(kind, "extract", forgetful)

    def name_model_finds(self, *names: str) -> None:
        """Add a stand-in for the name model, which these tests do not load: it finds exactly
        these names, as PERSON, wherever the text prints them."""
        from padpp.privacy.detectors.context import ContextDetector
        from padpp.privacy.detectors.id_shapes import IdShapes
        from padpp.privacy.finder import PiiFinder

        detectors = [IdShapes(), ContextDetector(), _Names(names)]
        finder = PiiFinder(detectors, required=[d.name for d in detectors])
        self.services.get_finder = lambda: finder

    def blind_detectors_to(self, *values: str) -> None:
        """Every layer of the finder misses these values, so only the last scan can stop them."""
        from padpp.privacy.finder import PiiFinder
        from tests.acceptance.conftest import cut_out

        find = PiiFinder.find

        def half_blind(finder, text, *args, **kwargs):
            return cut_out(find(finder, text, *args, **kwargs), text, values)

        self._patch.setattr(PiiFinder, "find", half_blind)

    def disable_detectors_and_scan(self) -> None:
        """Take out every guard that looks at the text: the finder finds nothing (not even what
        the rules read) and the gateway's last scan passes everything. Only for the test that
        shows the spy would catch a leak."""
        from padpp.gateway import gateway
        from padpp.privacy.finder import PiiFinder

        self._patch.setattr(PiiFinder, "find", lambda *args, **kwargs: [])
        self._patch.setattr(gateway, "scan_prompt", lambda *args, **kwargs: [])


class _Names:
    name = "names"

    def __init__(self, names):
        from padpp.privacy.detectors.base import Rank

        self.rank = Rank.NAME
        self.names = names

    def find(self, text, language):
        import re

        from padpp.models import Finding, Kind, Source

        return [
            Finding(Kind.PERSON, found.start(), found.end(), Source.deterministic, 0.9)
            for name in self.names
            for found in re.finditer(re.escape(name), text, re.IGNORECASE)
        ]


def _system(env, clock, chosen, monkeypatch) -> System:
    from padpp.services import build_services
    from padpp.settings import Settings

    spies = Spies()
    services = build_services(
        Settings.from_env(env),
        providers={zone: spies.provider(zone) for zone in ("local", "external")},
        clock=clock,
        sleep=lambda seconds: None,
        finder=chosen,
    )
    return System(services, spies, monkeypatch)


@pytest.fixture
def system(env, clock, fake_finder, monkeypatch):
    """The finder without models: ID shapes, context words, known values, the safety net."""
    return _system(env, clock, fake_finder, monkeypatch)


@pytest.fixture(scope="session")
def real_finder(models):  # noqa: F811  the fixture imported above
    """The finder the service builds, with the detector models. Each model loads once a run."""
    from padpp.privacy.finder import build_finder

    built = build_finder(models)
    assert built.ready
    return built


@pytest.fixture
def system_with_models(env, clock, real_finder, monkeypatch):
    """The service with the detector models. Skips when they are not in PADPP_MODELS_FOLDER."""
    return _system(env, clock, real_finder, monkeypatch)
