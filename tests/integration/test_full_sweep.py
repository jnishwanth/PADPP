"""Every template through the whole service, the worker included: nothing it writes to disk or to
the log may show a personal value of the document. The result, the vault and the original file
are all stored, so this covers what a thief of the data folder or the log would see.

Run twice: with the detector models, as the service runs for real, and with none at all, as a
service whose models failed to load runs. The light finder of the other integration tests is not
used here: it finds no name in free text (a spreadsheet's Notes), and a service never runs with
it."""

import pytest

from padpp.api.uploads import accept
from padpp.readers.ocr_models import OCR_MODELS
from padpp.services import build_services
from padpp.settings import Settings
from padpp.worker import Worker
from synthetic.generate import TEMPLATES, make
from tests.helpers import assert_no_pii
from tests.ocr_models import MODELS, needs_ocr, skip_without_ocr_models


def all_bytes(folder) -> str:
    return "\n".join(
        path.read_bytes().decode("latin-1") for path in sorted(folder.rglob("*")) if path.is_file()
    )


def sweep_one(services, template, capfd) -> None:
    sample = make(template, 1)
    if needs_ocr(sample.data):
        # Skipped when the tests have no OCR models; otherwise the service has them too (the
        # no-models test below links them into its folder).
        skip_without_ocr_models()
    document_id = accept(services, sample.data, sample.name).document_id
    assert Worker(services).run_once()
    assert services.documents.status(document_id) == "completed"
    seen = capfd.readouterr()
    assert_no_pii(all_bytes(services.settings.data_folder), sample.truth)
    assert_no_pii(seen.out + seen.err, sample.truth)


@pytest.mark.parametrize("template", TEMPLATES)
def test_no_personal_value_in_logs_or_storage(template, system_with_models, capfd):
    sweep_one(system_with_models.services, template, capfd)


@pytest.mark.parametrize("template", TEMPLATES)
def test_no_personal_value_in_logs_or_storage_without_the_models(template, env, tmp_path, capfd):
    # No detector model, but the OCR files if the tests have them: a scan needs them to be read
    # at all, and this test is about the detectors being missing, not the reader.
    empty = tmp_path / "no-models"
    empty.mkdir()
    for name in OCR_MODELS:
        if (MODELS / name).is_file():
            (empty / name).symlink_to(MODELS / name)
    services = build_services(Settings.from_env(env | {"PADPP_MODELS_FOLDER": str(empty)}))
    sweep_one(services, template, capfd)
