import pytest

from padpp.values.words import words_to_number


@pytest.mark.parametrize(
    "text,want",
    [
        ("Rupees Twelve Lakh Thirty-Four Thousand Five Hundred and Sixty Seven Only", 1234567),
        ("Forty Five Lakhs Seventy Five Thousand", 4575000),
        ("One Crore", 10000000),
        ("FortyFive Lakh", 4500000),
        ("Land belonging to", None),
        # The words the fake deeds print.
        ("Rupees Twenty Three Lakh Two Thousand Only", 2302000),
        ("Rupees Twelve Lakh Thirty Four Thousand Five Hundred and Sixty Seven Only", 1234567),
        ("Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven", 1234567),
        ("Rupees One Hundred and Thirteen Only", 113),
        ("Two Lakh and Fifty", 200050),
        ("one lac", 100000),
        ("TWO CRORES", 20000000),
        ("Ten Thousand", 10000),
        ("One Hundred Thousand", 100000),
        ("Twelve Hundred", 1200),
        ("Nineteen", 19),
        ("Zero", 0),
        ("One Crore Twenty Lakh Three Thousand Four Hundred Fifty Six", 12003456),
        # OCR drops spaces, and commas and full stops creep in.
        ("TwentyThree Lakh TwoThousand", 2302000),
        ("OneHundred", 100),
        ("Rupees Two Lakh, Fifty Thousand.", 250000),
        ("Fifty-Five", 55),
        ("Rupees Two Lakh Only /-", 200000),
        ("Rupees Two Lakh Only/-", 200000),
        ("Rupees Two Lakh Only /=", 200000),
        ("Two /- Lakh", None),
        # Not an amount in words.
        ("", None),
        ("Rupees Only", None),
        ("and", None),
        ("Twelve Lakh Banana", None),
        ("Twelve Five", None),
        ("Twenty Thirty", None),
        ("Lakh", None),
        ("Hundred", None),
        ("Two Lakh Three Lakh", None),
        ("One Thousand Two Lakh", None),
        ("One Hundred Hundred", None),
        ("One Zero", None),
    ],
)
def test_words_to_number(text, want):
    assert words_to_number(text) == want


def test_the_number_words_come_from_the_language_file(tmp_path, monkeypatch):
    # Same code, different file, different answers. So nothing is hard-coded.
    from padpp import languages

    (tmp_path / "xx.yaml").write_text(
        "number_words: {eka: 1, dasa: 10, sata: 100, sahasra: 1000}\n"
        "months: {}\nlabels: {}\nfiller_words: [matra]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(languages, "DEFAULT_FOLDER", tmp_path)
    assert words_to_number("matra eka sata dasa", "xx") == 110
    assert words_to_number("ekasatadasa", "xx") == 110  # joined words split by the file's words
    assert words_to_number("one hundred", "xx") is None


def test_figures_and_words_give_the_same_amount():
    # Requirement EDGE-4, which the acceptance tests check through the service.
    from padpp.values.numbers import parse_amount

    figures = parse_amount("₹12,34,567.00")
    words = words_to_number("Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven")
    assert words is not None and figures == words


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("x" * 60_000, id="no_known_word"),
        pytest.param("one" * 20_000, id="many_known_words"),
        pytest.param("Lakh" * 15_000, id="many_scale_words"),
    ],
)
def test_a_very_long_token_is_answered_quickly(token):
    # A scan can produce a long run of letters with no gaps. Splitting it must not take
    # time that grows with the square of its length.
    import time

    started = time.perf_counter()
    assert words_to_number(token) is None
    assert time.perf_counter() - started < 1.0
