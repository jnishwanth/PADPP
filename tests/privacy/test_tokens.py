import pytest

from padpp.models import Kind
from padpp.privacy.tokens import TokenBook


def test_same_person_same_token():
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, "K. Murugan") == "<PERSON_1>"
    assert b.token_for(Kind.PERSON, "MURUGAN K") == "<PERSON_1>"
    assert b.token_for(Kind.PERSON, "Lakshmi") == "<PERSON_2>"


def test_each_kind_counts_on_its_own():
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, "Lakshmi") == "<PERSON_1>"
    assert b.token_for(Kind.CONSUMER_NO, "12345") == "<CONSUMER_NO_1>"
    assert b.token_for(Kind.PERSON, "Basavaraj") == "<PERSON_2>"
    assert b.token_for(Kind.CONSUMER_NO, "99999") == "<CONSUMER_NO_2>"


def test_the_book_knows_its_document():
    assert TokenBook("d1").document_id == "d1"


@pytest.mark.parametrize(
    "first, second",
    [
        ("K. Murugan", "MURUGAN K"),
        ("Murugan, K.", "k murugan"),
        ("K.Murugan", "K Murugan"),
        ("  Selvi   Ammal ", "AMMAL SELVI"),
        ("S. Manimaran", "MANIMARAN S"),
        ("K. S. Balakrishnan", "Balakrishnan K S"),
        ("K. S. Balakrishnan", "Kumar Subramani Balakrishnan"),
        ("Balakrishnan K S", "S K Balakrishnan"),
        ("முருகன் க", "க முருகன்"),  # Tamil: the vowel signs are not word breaks
        ("Mürugan K", "MÜRUGAN k"),
    ],
)
def test_one_person_written_differently_has_one_token(first, second):
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, first) == b.token_for(Kind.PERSON, second) == "<PERSON_1>"


@pytest.mark.parametrize(
    "first, second",
    [
        ("Murugan", "Murugan Selvaraj"),  # a subset of the parts is not the same person
        ("Murugan Selvaraj", "Murugan"),
        ("K. Murugan", "S. Murugan"),
        ("K. Murugan", "Karthik K Murugan"),
        ("Karthik Murugan", "Kumar Murugan"),
        ("Murugan K", "Murugan Selvaraj K"),
        ("முருகன்", "முருகன் செல்வராஜ்"),
        # An initial on each side must not stand in for a full word on the other.
        ("S. Murugan", "M. Senthil"),
        ("K. Ravi", "R. Kumar"),
        ("L. Kannan", "K. Lakshmi"),
        ("M. S. Kumar", "K. S. Mani"),
        ("A. Basavaraj", "B. Anitha"),
        # Each of the two rules has a pair that only that rule keeps apart.
        ("K S", "Kumar Selvam"),  # no full word in common is the only thing wrong here
        ("K. Murugan Ravi", "R. Murugan Kumar"),  # initials on both sides is the only fault
    ],
)
def test_two_different_people_have_two_tokens(first, second):
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, first) != b.token_for(Kind.PERSON, second)


def test_a_name_never_merges_on_a_subset_even_in_either_order_of_arrival():
    for names in (["Murugan", "Murugan Selvaraj"], ["Murugan Selvaraj", "Murugan"]):
        b = TokenBook("d1")
        tokens = [b.token_for(Kind.PERSON, n) for n in names]
        assert sorted(tokens) == ["<PERSON_1>", "<PERSON_2>"]
        assert b.token_for(Kind.PERSON, "SELVARAJ MURUGAN") == b.token_for(
            Kind.PERSON, "Murugan Selvaraj"
        )


def test_an_initial_cannot_pick_between_two_people_it_could_be():
    # "K Murugan" could be either; guessing could mix up two people, so it gets its own token.
    b = TokenBook("d1")
    kumar = b.token_for(Kind.PERSON, "Kumar Murugan")
    karthik = b.token_for(Kind.PERSON, "Karthik Murugan")
    assert kumar != karthik
    k = b.token_for(Kind.PERSON, "K Murugan")
    assert k not in (kumar, karthik)
    assert b.token_for(Kind.PERSON, "MURUGAN K") == k
    assert b.token_for(Kind.PERSON, "karthik murugan") == karthik


def test_a_later_full_name_joins_an_earlier_initial_but_cannot_then_join_a_rival():
    b = TokenBook("d1")
    first = b.token_for(Kind.PERSON, "K. Murugan")
    assert b.token_for(Kind.PERSON, "Karthik Murugan") == first
    # "Kumar" would also fit "K. Murugan", but it clashes with Karthik, who is already in.
    assert b.token_for(Kind.PERSON, "Kumar Murugan") != first


TITLES = frozenset({"thiru", "tmt", "selvi", "dr", "mr"})


@pytest.mark.parametrize(
    "first, second",
    [
        # A name model may take the title into its person and miss it in the next mention.
        ("Thiru. S. Manimaran", "MANIMARAN S"),
        ("S. Manimaran", "Thiru. S. Manimaran"),
        ("Tmt. Swarnalatha Medikonda", "Swarnalatha Medikonda"),
        ("Dr. K. Murugan", "Thiru. MURUGAN K"),
        # A title that is also a name stays a name when only one word would be left.
        ("Selvi Ammal", "AMMAL SELVI"),
    ],
)
def test_a_title_is_not_part_of_the_name_when_comparing(first, second):
    b = TokenBook("d1", titles=TITLES)
    assert b.token_for(Kind.PERSON, first) == b.token_for(Kind.PERSON, second) == "<PERSON_1>"


@pytest.mark.parametrize(
    "first, second",
    [
        ("Thiru. K. Murugan", "Thiru. S. Murugan"),
        ("Thiru. Murugan", "Murugan Selvaraj"),
        ("Thiru. K. Murugan", "Tmt. K. Murugan Selvi"),
    ],
)
def test_a_title_never_merges_two_people(first, second):
    b = TokenBook("d1", titles=TITLES)
    assert b.token_for(Kind.PERSON, first) != b.token_for(Kind.PERSON, second)


def test_without_titles_the_words_all_count():
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, "Thiru. S. Manimaran") != b.token_for(
        Kind.PERSON, "MANIMARAN S"
    )


def test_a_name_with_no_letters_still_gets_a_token_and_the_same_again_matches():
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, "...") == b.token_for(Kind.PERSON, " ... ")
    assert b.token_for(Kind.PERSON, "...") != b.token_for(Kind.PERSON, "---")


@pytest.mark.parametrize(
    "kind, first, second",
    [
        (Kind.CONSUMER_NO, "1234 5678 90", "1234567890"),
        (Kind.CONSUMER_NO, "1234-5678-90", "1234 5678 90"),
        (Kind.PAN, "abcde5678f", "ABCDE 5678 F"),
        (Kind.ADDRESS, "12, Gandhi Road,  Salem", "12 gandhi road salem"),
        (Kind.AMOUNT, "1,00,000.00", "100000.00"),
        (Kind.PLACE, "Salem", "SALEM."),
    ],
)
def test_other_kinds_match_ignoring_spaces_punctuation_and_case(kind, first, second):
    b = TokenBook("d1")
    assert b.token_for(kind, first) == b.token_for(kind, second)


def test_other_kinds_do_not_match_on_reordered_words():
    b = TokenBook("d1")
    assert b.token_for(Kind.ADDRESS, "Gandhi Road Salem") != b.token_for(
        Kind.ADDRESS, "Salem Gandhi Road"
    )


def test_different_kinds_with_the_same_text_get_different_tokens():
    b = TokenBook("d1")
    assert b.token_for(Kind.PHONE, "9876543210") != b.token_for(Kind.NUMBER, "9876543210")


def test_originals_gives_every_token_with_its_kind_and_first_spelling():
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "K. Murugan")
    b.token_for(Kind.PERSON, "MURUGAN K")
    b.token_for(Kind.AADHAAR, "4821 7736 1094")
    assert b.originals() == {
        "<PERSON_1>": (Kind.PERSON, "K. Murugan"),
        "<AADHAAR_1>": (Kind.AADHAAR, "4821 7736 1094"),
    }


def test_originals_is_a_copy():
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "Lakshmi")
    b.originals().clear()
    assert len(b.originals()) == 1


def test_two_books_do_not_share_tokens():
    a, b = TokenBook("d1"), TokenBook("d2")
    a.token_for(Kind.PERSON, "Lakshmi")
    assert b.token_for(Kind.PERSON, "Basavaraj") == "<PERSON_1>"
    assert "<PERSON_2>" not in b.originals()


def test_a_father_and_his_son_in_one_deed_line_are_two_people():
    # "S. Murugan, S/o M. Selvaraj": the two names share no full word and have initials on
    # both sides, so they must never be the same person.
    b = TokenBook("d1")
    assert b.token_for(Kind.PERSON, "S. Murugan") == "<PERSON_1>"
    assert b.token_for(Kind.PERSON, "M. Selvaraj") == "<PERSON_2>"


def test_initials_expand_one_way_and_need_one_full_word_in_common():
    b = TokenBook("d1")
    a = b.token_for(Kind.PERSON, "K. S. Balakrishnan")
    assert b.token_for(Kind.PERSON, "Kumar Subramani Balakrishnan") == a
    assert b.token_for(Kind.PERSON, "Balakrishnan K S") == a
    # Two names with only initials in common are not the same person either.
    assert b.token_for(Kind.PERSON, "K. S.") not in (a,)


@pytest.mark.parametrize(
    "kind, first, second",
    [
        (Kind.SURVEY_NO, "12/3", "1/23"),
        (Kind.SURVEY_NO, "S.No. 123/4A", "S.No. 12/34A"),
        (Kind.PLOT_NO, "1-23", "12-3"),
        (Kind.EXTENT, "1.25 acres", "12.5 acres"),
        (Kind.AMOUNT, "1,000.00", "10,000.0"),
        (Kind.ADDRESS, "No. 1, 23rd Cross", "No. 12, 3rd Cross"),
        (Kind.PLACE, "Pettai 1 2", "Pettai 12"),
    ],
)
def test_values_that_differ_only_where_the_groups_break_are_different_values(kind, first, second):
    b = TokenBook("d1")
    assert b.token_for(kind, first) != b.token_for(kind, second)


@pytest.mark.parametrize(
    "kind, first, second",
    [
        (Kind.SURVEY_NO, "S.No. 123/4A", "s no 123/4a"),
        (Kind.EXTENT, "1.25 Acres", "1.25 acres"),
        (Kind.AMOUNT, "1,000.00", "1000"),
        (Kind.AMOUNT, "Rs. 1,00,000/-", "100000.00"),
        (Kind.AMOUNT, "1,000.00", "\u20b91,000"),
    ],
)
def test_the_same_value_written_differently_is_still_one_token(kind, first, second):
    b = TokenBook("d1")
    assert b.token_for(kind, first) == b.token_for(kind, second)


def test_an_amount_that_cannot_be_read_is_compared_as_text():
    b = TokenBook("d1")
    assert b.token_for(Kind.AMOUNT, "about ten") == b.token_for(Kind.AMOUNT, "About  Ten")
    assert b.token_for(Kind.AMOUNT, "about ten") != b.token_for(Kind.AMOUNT, "about tens")


@pytest.mark.parametrize("unreadable", ["(1000)", "1000-", "1 000", "1000 only"])
@pytest.mark.parametrize("first", ["readable", "unreadable"])
def test_an_amount_that_cannot_be_read_never_shares_a_token_with_one_that_can(unreadable, first):
    b = TokenBook("d1")
    order = ["1,000", unreadable] if first == "readable" else [unreadable, "1,000"]
    tokens = [b.token_for(Kind.AMOUNT, value) for value in order]
    assert tokens[0] != tokens[1]


def test_two_acres_ten_guntas_is_not_two_point_one_zero_acres():
    b = TokenBook("d1")
    assert b.token_for(Kind.EXTENT, "2-10") != b.token_for(Kind.EXTENT, "2.10")
    assert b.token_for(Kind.EXTENT, "2-10 acres") != b.token_for(Kind.EXTENT, "2.10 acres")
    assert b.token_for(Kind.EXTENT, "2.10 Acres") == b.token_for(Kind.EXTENT, "2.10 acres")


def test_an_extent_with_no_letters_or_digits_is_compared_as_written():
    b = TokenBook("d1")
    assert b.token_for(Kind.EXTENT, "...") != b.token_for(Kind.EXTENT, "---")
    assert b.token_for(Kind.EXTENT, "...") == b.token_for(Kind.EXTENT, " ... ")


# ---- A long list of names stays quick, and gives the same tokens as comparing with every one ----


class _CompareWithEvery(TokenBook):
    """The first version of the book: a new spelling is compared with every token there is."""

    def _person(self, value, parts):
        from padpp.privacy.tokens import _same_person

        exact = (Kind.PERSON, " ".join(sorted(parts)))
        if exact in self._by_key:
            return self._by_key[exact]
        fits = [
            token
            for token, (kind, _, spellings) in self._entries.items()
            if kind == Kind.PERSON and all(_same_person(parts, s) for s in spellings)
        ]
        if len(fits) == 1:
            token = fits[0]
            self._entries[token][2].append(parts)
        else:
            token = self._new(Kind.PERSON, value, [parts])
        self._by_key[exact] = token
        return token


def test_the_index_of_names_gives_the_tokens_that_comparing_with_every_one_gives():
    import random

    rng = random.Random(7)
    words = ["ravi", "kumar", "asha", "rao", "devi", "k", "r", "a", "s", "murugan", "senthil", "m"]
    names = [" ".join(rng.choices(words, k=rng.randint(1, 3))) for _ in range(2000)]
    names += ["", "--", "Dr. K. Murugan", "Murugan K", "S Murugan"]
    fast, slow = TokenBook("d"), _CompareWithEvery("d")
    for name in names:
        assert fast.token_for(Kind.PERSON, name) == slow.token_for(Kind.PERSON, name), name
    assert fast.originals() == slow.originals()


def test_ten_thousand_different_names_take_seconds_not_minutes():
    import time

    book = TokenBook("d")
    started = time.monotonic()
    tokens = [book.token_for(Kind.PERSON, f"Person{n:05d} Kumar{n:05d}") for n in range(10_000)]
    assert len(set(tokens)) == 10_000
    assert time.monotonic() - started < 5
