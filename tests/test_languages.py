from pathlib import Path

import pytest

from padpp.languages import get_language


def test_english_has_the_words_later_tasks_rely_on():
    en = get_language("en")
    for word in ("lakh", "lakhs", "lac", "crore", "crores", "hundred", "thousand"):
        assert word in en.number_words
    assert en.number_words["lakh"] == en.number_words["lakhs"] == en.number_words["lac"] == 100000
    assert en.number_words["crore"] == 10_000_000
    assert en.months["october"] == en.months["oct"] == 10
    # The file has labels for the three types that read text by label: bills, deeds and notices.
    assert set(en.labels) == {"eb_bill", "public_notice", "sale_deed"}


def test_the_same_object_comes_back_each_time():
    assert get_language("en") is get_language("en")


def test_an_unknown_code_names_only_the_code():
    with pytest.raises(KeyError) as error:
        get_language("zz")
    assert error.value.args == ("zz",)


@pytest.mark.parametrize("code", ["../en", "en/../en", "", "EN.yaml", "/etc/passwd"])
def test_a_code_cannot_point_outside_the_folder(code, tmp_path):
    (tmp_path / "en.yaml").write_text("number_words: {}\nmonths: {}\nlabels: {}\n")
    with pytest.raises(KeyError):
        get_language(code, tmp_path)


def test_a_folder_can_be_given(tmp_path: Path):
    (tmp_path / "xx.yaml").write_text(
        "number_words: {Eka: 1}\nmonths: {Magh: 1}\nlabels: {bill: {total: [Jumla]}}\n",
        encoding="utf-8",
    )
    language = get_language("xx", tmp_path)
    # Words are compared without regard to case, so they are stored in lower case.
    assert language.number_words == {"eka": 1}
    assert language.months == {"magh": 1}
    assert language.labels == {"bill": {"total": ["Jumla"]}}


def test_a_broken_file_names_the_code_and_nothing_from_inside_it(tmp_path: Path):
    (tmp_path / "xx.yaml").write_text("number_words: {eka: Rs 5,00,000 of Asha Rao}\n")
    with pytest.raises(ValueError) as error:
        get_language("xx", tmp_path)
    assert "Asha" not in str(error.value)
    assert "xx" in str(error.value)
