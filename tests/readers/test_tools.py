import pytest

from padpp.readers.document import PDF_READERS, load_tools


def tools_file(tmp_path, text):
    path = tmp_path / "tools.yaml"
    path.write_text(text)
    return path


def test_the_reader_is_the_one_named_in_the_file(tmp_path):
    tools = load_tools(tools_file(tmp_path, "pdf_reader: pdfplumber\nocr_engine: null\n"))
    assert type(tools.pdf_reader) is PDF_READERS["pdfplumber"]


@pytest.mark.parametrize("name", ["nothing", "os", "../pdf_pdfplumber", "[a, b]", "null", "5"])
def test_a_name_that_is_not_in_the_list_is_refused_and_imports_nothing(tmp_path, name):
    with pytest.raises(ValueError, match="pdf_reader"):
        load_tools(tools_file(tmp_path, f"pdf_reader: {name}\nocr_engine: null\n"))


def test_the_readers_module_imports_nothing_by_a_computed_name():
    """The check GW-1 makes (tests/acceptance/test_gateway.py) finds nothing in this module."""
    from pathlib import Path

    from tests.acceptance.test_gateway import sneaky_calls

    source = Path(load_tools.__code__.co_filename).read_text("utf-8")
    assert sneaky_calls(source) == set()


def test_the_ocr_engine_and_the_clean_up_are_the_ones_named_in_the_file(tmp_path):
    from padpp.readers.document import OCR_ENGINES

    text = "pdf_reader: pdfplumber\nocr_engine: rapidocr\nocr_clean_up: false\n"
    tools = load_tools(tools_file(tmp_path, text), models_folder=tmp_path)
    assert type(tools.ocr_engine) is OCR_ENGINES["rapidocr"]
    assert tools.ocr_clean_up is False
    assert load_tools(tools_file(tmp_path, text.replace("false", "true"))).ocr_clean_up is True


@pytest.mark.parametrize("name", ["tesseract", "os", "../ocr_rapidocr", "[a, b]", "5"])
def test_an_ocr_engine_that_is_not_in_the_list_is_refused(tmp_path, name):
    with pytest.raises(ValueError, match="ocr_engine"):
        load_tools(tools_file(tmp_path, f"pdf_reader: pdfplumber\nocr_engine: {name}\n"))


@pytest.mark.parametrize("value", ["yes please", "1", "[true]"])
def test_clean_up_must_be_true_or_false(tmp_path, value):
    with pytest.raises(ValueError, match="ocr_clean_up"):
        load_tools(tools_file(tmp_path, f"pdf_reader: pdfplumber\nocr_clean_up: {value}\n"))
