"""Fetching the detector models once, and then keeping every library offline.

The fetching itself is replaced by small fakes, so these tests need no network and no 2 GB of
models. The one test that does need the real models is in tests/privacy/test_detectors.py.
"""

import os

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

    def chitragupta(folder):
        calls.append("chitragupta")
        folder.mkdir(parents=True)
        (folder / "model.safetensors").write_bytes(b"x")

    def gliner(folder):
        calls.append("gliner")
        folder.mkdir(parents=True)
        (folder / "pytorch_model.bin").write_bytes(b"x")

    def ocr(folder):
        calls.append("ocr")

    monkeypatch.setattr(setup_models, "_fetch_chitragupta", chitragupta)
    monkeypatch.setattr(setup_models, "_fetch_gliner", gliner)
    monkeypatch.setattr(setup_models, "fetch_ocr_models", ocr)
    return calls


def test_a_missing_model_is_fetched_and_the_libraries_go_offline(tmp_path, fakes):
    ensure_models(tmp_path)
    assert fakes == ["gliner", "chitragupta", "ocr"]
    assert (tmp_path / setup_models.CHITRAGUPTA_FOLDER / "model.safetensors").exists()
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
    # The OCR fetch is asked every time and skips a file that is there and right by itself.
    assert fakes == ["ocr"]


def test_a_half_finished_download_is_fetched_again(tmp_path, fakes):
    """A folder with no finished-mark may hold half a file. It is not trusted."""
    ensure_models(tmp_path)
    (tmp_path / setup_models.GLINER_FOLDER / setup_models.DONE).unlink()
    fakes.clear()
    ensure_models(tmp_path)
    assert fakes == ["gliner", "ocr"]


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


def test_the_second_model_is_fetched_even_when_the_first_fails(tmp_path, monkeypatch, fakes):
    monkeypatch.setattr(setup_models, "_fetch_gliner", lambda folder: 1 / 0)
    with pytest.raises(ModelsUnavailable):
        ensure_models(tmp_path)
    assert fakes == ["chitragupta", "ocr"]
    assert (tmp_path / setup_models.CHITRAGUPTA_FOLDER / setup_models.DONE).exists()


def test_fetching_draws_no_progress_bar(tmp_path, fakes, monkeypatch):
    """OBS-1: a progress bar is not a JSON line. It is switched off for the library that draws it.
    The library is put in the state of a fresh process first: bars on, no environment setting."""
    import importlib

    from huggingface_hub.utils import are_progress_bars_disabled

    # `huggingface_hub.utils.tqdm` as an attribute is the class, so ask for the module by name.
    hub_tqdm = importlib.import_module("huggingface_hub.utils.tqdm")

    monkeypatch.setattr(hub_tqdm, "HF_HUB_DISABLE_PROGRESS_BARS", None)
    monkeypatch.setitem(hub_tqdm.progress_bar_states, "_global", True)
    assert not are_progress_bars_disabled()
    ensure_models(tmp_path)
    assert are_progress_bars_disabled()


def test_the_ocr_models_are_fetched_by_the_same_call_and_a_failure_is_reported(
    tmp_path, fakes, monkeypatch
):
    def broken(folder):
        raise OSError("Murugan Selvaraj")

    monkeypatch.setattr(setup_models, "fetch_ocr_models", broken)
    with pytest.raises(ModelsUnavailable) as error:
        ensure_models(tmp_path)
    assert "OCR" in str(error.value) and "Murugan" not in repr(error.value)
    # The detector models were still fetched, and the libraries are offline all the same.
    assert fakes == ["gliner", "chitragupta"]
    assert os.environ["HF_HUB_OFFLINE"] == "1"


# ---- What the log says while the models are fetched (a first run must not be a mystery) ----


def _events(capsys) -> list[dict]:
    import json

    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


def test_each_fetch_says_which_model_and_from_which_site(tmp_path, fakes, capsys):
    ensure_models(tmp_path)
    events = _events(capsys)
    started = [(e["model"], e["source"]) for e in events if e["event"] == "model_fetch_started"]
    assert started == [
        (setup_models.GLINER_FOLDER, "huggingface.co"),
        (setup_models.CHITRAGUPTA_FOLDER, "huggingface.co"),
        ("ocr", "modelscope.cn"),
    ]
    ready = [e["model"] for e in events if e["event"] == "model_ready"]
    assert ready == [setup_models.GLINER_FOLDER, setup_models.CHITRAGUPTA_FOLDER, "ocr"]


def test_a_model_already_there_is_not_announced(tmp_path, fakes, capsys, monkeypatch):
    import hashlib

    # One stand-in OCR file, already in place with the right fingerprint.
    monkeypatch.setattr(
        setup_models, "OCR_MODELS", {"x.onnx": ("unused", hashlib.sha256(b"x").hexdigest())}
    )
    (tmp_path / "x.onnx").write_bytes(b"x")
    ensure_models(tmp_path)
    capsys.readouterr()
    ensure_models(tmp_path)
    assert [e for e in _events(capsys) if e["event"] == "model_fetch_started"] == []


def test_a_failed_fetch_names_the_model_the_site_and_the_kind_of_error(
    tmp_path, monkeypatch, fakes, capsys
):
    def broken(folder):
        raise ConnectionError("quotes a name: Murugan Selvaraj")

    monkeypatch.setattr(setup_models, "_fetch_gliner", broken)
    with pytest.raises(ModelsUnavailable) as stopped:
        ensure_models(tmp_path)
    assert stopped.value.missing == (setup_models.GLINER_FOLDER,)
    out = capsys.readouterr().err
    assert "Murugan" not in out
    import json

    [failed] = [e for e in map(json.loads, out.splitlines()) if e["event"] == "model_fetch_failed"]
    assert (failed["level"], failed["model"], failed["source"], failed["error"]) == (
        "warning",
        setup_models.GLINER_FOLDER,
        "huggingface.co",
        "ConnectionError",
    )


def test_a_failed_ocr_fetch_is_named_as_the_ocr_models(tmp_path, monkeypatch, fakes):
    monkeypatch.setattr(setup_models, "fetch_ocr_models", lambda folder: 1 / 0)
    with pytest.raises(ModelsUnavailable) as stopped:
        ensure_models(tmp_path)
    assert stopped.value.missing == ("ocr",)
