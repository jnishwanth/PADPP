"""Fetching the detector models once, and then keeping every library offline.

The fetching itself is replaced by small fakes, so these tests need no network and no 2 GB of
models. The one test that does need the real models is in tests/privacy/test_detectors.py.
"""

import hashlib
import io
import os
import zipfile

import pytest

from padpp import setup_models
from padpp.setup_models import ModelsUnavailable, ensure_models


@pytest.fixture
def offline_env(monkeypatch):
    """Lets a test call ensure_models and have the environment put back afterwards."""
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        monkeypatch.delenv(name, raising=False)
    from huggingface_hub import constants

    monkeypatch.setattr(constants, "HF_HUB_OFFLINE", False)


@pytest.fixture
def fakes(monkeypatch, offline_env):
    """Both downloads replaced. Each call is written down."""
    calls = []

    def spacy(folder):
        calls.append("spacy")
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text("{}")

    def gliner(folder):
        calls.append("gliner")
        folder.mkdir(parents=True)
        (folder / "pytorch_model.bin").write_bytes(b"x")

    monkeypatch.setattr(setup_models, "_fetch_spacy", spacy)
    monkeypatch.setattr(setup_models, "_fetch_gliner", gliner)
    return calls


def test_a_missing_model_is_fetched_and_the_libraries_go_offline(tmp_path, fakes):
    ensure_models(tmp_path)
    assert fakes == ["spacy", "gliner"]
    assert (tmp_path / setup_models.SPACY_FOLDER / "meta.json").exists()
    assert (tmp_path / setup_models.GLINER_FOLDER / "pytorch_model.bin").exists()
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"
    from huggingface_hub import constants

    # Set before the library was imported, an environment variable would do. It was not.
    assert constants.HF_HUB_OFFLINE is True


def test_models_already_there_are_not_fetched_again(tmp_path, fakes):
    ensure_models(tmp_path)
    fakes.clear()
    ensure_models(tmp_path)
    assert fakes == []


def test_a_half_finished_download_is_fetched_again(tmp_path, fakes):
    """A folder with no finished-mark may hold half a file. It is not trusted."""
    ensure_models(tmp_path)
    (tmp_path / setup_models.GLINER_FOLDER / setup_models.DONE).unlink()
    fakes.clear()
    ensure_models(tmp_path)
    assert fakes == ["gliner"]


def test_a_failed_download_leaves_no_folder_that_looks_finished(tmp_path, monkeypatch, fakes):
    def broken(folder):
        folder.mkdir(parents=True)
        (folder / "half").write_bytes(b"x")
        raise OSError("quotes a name: Murugan Selvaraj")

    monkeypatch.setattr(setup_models, "_fetch_gliner", broken)
    with pytest.raises(ModelsUnavailable) as stopped:
        ensure_models(tmp_path)
    assert "Murugan" not in str(stopped.value) and stopped.value.__cause__ is None
    assert not (tmp_path / setup_models.GLINER_FOLDER).exists()


def test_the_libraries_go_offline_even_when_a_fetch_fails(tmp_path, monkeypatch, fakes):
    """The service goes on without the models. It must not then phone home for them."""
    monkeypatch.setattr(setup_models, "_fetch_gliner", lambda folder: 1 / 0)
    with pytest.raises(ModelsUnavailable):
        ensure_models(tmp_path)
    assert os.environ["HF_HUB_OFFLINE"] == "1"


def wheel(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def test_the_spacy_wheel_must_match_its_pinned_checksum(tmp_path, monkeypatch):
    data = wheel({"x/y": b"1"})
    monkeypatch.setattr(setup_models, "_download", lambda url, to: to.write_bytes(data))
    monkeypatch.setattr(setup_models, "SPACY_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        setup_models._fetch_spacy(tmp_path / "spacy")
    assert not (tmp_path / "spacy").exists()


def test_only_the_model_folder_is_taken_from_the_spacy_wheel(tmp_path, monkeypatch):
    inner = f"en_core_web_lg/{setup_models.SPACY_FOLDER}"
    data = wheel(
        {
            f"{inner}/meta.json": b"{}",
            f"{inner}/ner/model": b"weights",
            "en_core_web_lg/__init__.py": b"print('code that must not run')",
            f"{inner}/../../../escape.txt": b"outside",
        }
    )
    monkeypatch.setattr(setup_models, "_download", lambda url, to: to.write_bytes(data))
    monkeypatch.setattr(setup_models, "SPACY_SHA256", hashlib.sha256(data).hexdigest())
    setup_models._fetch_spacy(tmp_path / "spacy")
    assert sorted(p.name for p in (tmp_path / "spacy").iterdir()) == ["meta.json", "ner"]
    assert not (tmp_path / "escape.txt").exists()
