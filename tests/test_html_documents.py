"""A web page goes through the same pipeline as any other document.

The detectors are the two that need no model, plus a fake that knows one officer's name (what
the real name model is for), so nothing here loads the real models.
"""

import html
import json
import re

import pytest

from padpp.models import DocType, Finding, Kind, Sensitivity, Source
from padpp.pipeline import Pipeline
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import PiiFinder
from synthetic.generate import make
from tests.gateway.conftest import Spy
from tests.helpers import page_texts

OFFICER = "Basavaraj Hiremath"


class OfficerNames:
    name, rank = "officer-names", Rank.NAME

    def find(self, text, language):
        return [
            Finding(Kind.PERSON, m.start(), m.end(), Source.local_model, 0.9)
            for m in re.finditer(r"\s+".join(OFFICER.split()), text)
        ]


@pytest.fixture
def web_services(env, clock):
    from padpp.services import build_services
    from padpp.settings import Settings

    detectors = [IdShapes(), ContextDetector(), OfficerNames()]
    finder = PiiFinder(detectors, required=[d.name for d in detectors])
    providers = {"local": Spy("local"), "external": Spy("external")}
    return build_services(
        Settings.from_env(env),
        providers=providers,
        clock=clock,
        sleep=lambda s: None,
        finder=finder,
    )


@pytest.fixture
def process(web_services):
    from padpp.api.uploads import accept

    def run(data: bytes):
        return Pipeline(web_services).process(accept(web_services, data, "page.html").document_id)

    return run


def circular_html(before: str = "", after: str = "", change: dict | None = None) -> tuple:
    """The made-up circular as a web page, one paragraph for each printed line, and its truth."""
    sample = make("notice_circular", 1)
    lines = page_texts(sample.data)[0].splitlines()[1:]  # the first line is a banner for printing
    body = "\n".join(f"<p>{html.escape(line)}</p>" for line in lines)
    for old, new in (change or {}).items():
        body = body.replace(old, new)
    page = (
        f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>x</title>'
        f"{before}</head>\n<body>\n{body}\n{after}</body></html>"
    )
    return page.encode("utf-8"), sample.truth.fields


def test_a_government_circular_in_html_is_a_public_notice_with_its_title_and_date(process):
    data, truth = circular_html()
    result = process(data)
    assert result.document_type == DocType.PUBLIC_NOTICE
    assert result.sensitivity == Sensitivity.PUBLIC
    assert result.fields["title"].value == truth["title"]
    assert result.fields["date"].value == truth["date"].isoformat()
    assert result.fields["reference_number"].value == truth["reference_number"]
    assert result.fields["issuing_authority"].value == truth["issuing_authority"]


def test_what_is_in_a_script_a_style_or_a_comment_is_ignored(process):
    # Each of these would make the page RESTRICTED if it were read: an Aadhaar and a PAN.
    data, truth = circular_html(
        before="<style>/* PAN ABCDE1234F */</style>",
        after=(
            "<script>var id = 'Aadhaar 4821 7736 1090'; x = 'Subject: Another notice';</script>"
            "<!-- PAN ABCDE1234F -->"
        ),
    )
    result = process(data)
    assert result.document_type == DocType.PUBLIC_NOTICE
    assert result.sensitivity == Sensitivity.PUBLIC
    assert result.fields["title"].value == truth["title"]
    assert "Another notice" not in json.dumps(result.to_json())


def test_a_page_that_names_a_person_is_not_public(process):
    data, _ = circular_html(
        change={
            "come into effect at once.": f"come into effect at once. Queries go to Sri. {OFFICER}."
        }
    )
    result = process(data)
    assert result.document_type == DocType.PUBLIC_NOTICE
    assert result.sensitivity != Sensitivity.PUBLIC
    assert "Hiremath" not in json.dumps(result.to_json())


def test_a_page_with_an_aadhaar_number_is_restricted(process):
    data, _ = circular_html(after="<p>Aadhaar 4821 7736 1090</p>")
    result = process(data)
    assert result.sensitivity == Sensitivity.RESTRICTED
    assert "4821 7736 1090" not in json.dumps(result.to_json())
