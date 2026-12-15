from contextlib import closing

import pytest
from cryptography.exceptions import InvalidTag

from padpp.models import Kind, Sensitivity
from padpp.privacy.crypto import KeyGone
from padpp.privacy.redaction import RedactionRules, Rule
from padpp.privacy.tokens import TokenBook
from padpp.privacy.vault import Vault
from tests.conftest import raw_bytes


def test_vault_never_holds_a_full_aadhaar(vault):
    b = TokenBook("d1")
    t = b.token_for(Kind.AADHAAR, "4821 7736 1094")
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[t] == "XXXX-XXXX-1094"


@pytest.fixture
def setup(vault):
    """Only for the keys it makes: d1 and d2."""


def stored(db, document_id):
    with closing(db.connect()) as conn:
        return conn.execute("SELECT * FROM vault WHERE document_id = ?", (document_id,)).fetchall()


def test_values_come_back_by_token(setup, vault):
    b = TokenBook("d1")
    p = b.token_for(Kind.PERSON, "K. Murugan")
    n = b.token_for(Kind.CONSUMER_NO, "1234 5678 90")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    assert vault.load("d1") == {p: "K. Murugan", n: "1234 5678 90"}


def test_a_pan_is_kept_in_full_so_that_a_permitted_user_can_see_it(setup, vault):
    b = TokenBook("d1")
    t = b.token_for(Kind.PAN, "ABCDE5678F")
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[t] == "ABCDE5678F"


def test_the_code_hides_an_aadhaar_even_if_the_rules_file_says_to_keep_it(db, keys, setup):
    class Careless(RedactionRules):
        def __init__(self):
            pass

        def rule(self, kind, sensitivity):
            return Rule("token", "token", "full")

    b = TokenBook("d1")
    t = b.token_for(Kind.AADHAAR, "4821 7736 1094")
    Vault(db, keys, Careless()).save(b, Sensitivity.RESTRICTED)
    assert Vault(db, keys, Careless()).load("d1")[t] == "XXXX-XXXX-1094"


def test_the_rules_file_alone_keeps_an_aadhaar_out_of_the_vault(rules):
    # The other check: the file says "mask", with no help from the code's own guard.
    assert rules.rule(Kind.AADHAAR, Sensitivity.CONFIDENTIAL).vault == "mask"
    assert rules.rule(Kind.AADHAAR, Sensitivity.RESTRICTED).vault == "mask"


def test_a_kind_the_rules_do_not_cover_is_kept_masked(db, keys, setup, tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text("{}", "utf-8")
    b = TokenBook("d1")
    t = b.token_for(Kind.PHONE, "98765 43210")
    Vault(db, keys, RedactionRules.load(path)).save(b, Sensitivity.CONFIDENTIAL)
    assert Vault(db, keys, RedactionRules.load(path)).load("d1")[t] == "XXXXXX3210"


def test_nothing_readable_is_in_the_database_files(setup, vault, db_path):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "K. Murugan")
    b.token_for(Kind.PAN, "ABCDE5678F")
    b.token_for(Kind.ADDRESS, "12 Gandhi Road, Salem")
    vault.save(b, Sensitivity.RESTRICTED)
    data = raw_bytes(db_path)
    for secret in (b"Murugan", b"ABCDE5678F", b"Gandhi", b"Salem"):
        assert secret not in data
    assert b"<PERSON_1>" in data  # tokens are not secret; they are how a row is found


def test_one_documents_key_cannot_open_another_documents_entries(setup, vault, db):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "K. Murugan")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    with closing(db.connect()) as conn, conn:
        conn.execute("UPDATE vault SET document_id = 'd2'")
    with pytest.raises(InvalidTag):
        vault.load("d2")


def test_an_entry_moved_to_another_token_is_refused(setup, vault, db):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "K. Murugan")
    b.token_for(Kind.PERSON, "Lakshmi")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    with closing(db.connect()) as conn, conn:
        conn.execute("DELETE FROM vault WHERE token = '<PERSON_2>'")
        conn.execute("UPDATE vault SET token = '<PERSON_2>' WHERE token = '<PERSON_1>'")
    with pytest.raises(InvalidTag):
        vault.load("d1")


def test_the_documents_are_kept_apart(setup, vault):
    a, b = TokenBook("d1"), TokenBook("d2")
    ta = a.token_for(Kind.PERSON, "Lakshmi")
    tb = b.token_for(Kind.PERSON, "Basavaraj")
    assert ta == tb
    vault.save(a, Sensitivity.CONFIDENTIAL)
    vault.save(b, Sensitivity.CONFIDENTIAL)
    assert vault.load("d1") == {ta: "Lakshmi"}
    assert vault.load("d2") == {tb: "Basavaraj"}


def test_saving_again_replaces_the_entries(setup, vault):
    b = TokenBook("d1")
    t = b.token_for(Kind.PERSON, "Lakshmi")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    vault.save(b, Sensitivity.CONFIDENTIAL)
    assert vault.load("d1") == {t: "Lakshmi"}


def test_a_document_with_nothing_to_hide_has_an_empty_vault(setup, vault):
    vault.save(TokenBook("d1"), Sensitivity.PUBLIC)
    assert vault.load("d1") == {}


def test_without_the_key_the_vault_cannot_be_read_or_written(setup, vault, keys):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "Lakshmi")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        vault.load("d1")
    with pytest.raises(KeyGone):
        vault.save(b, Sensitivity.CONFIDENTIAL)


def test_a_document_that_never_existed_has_no_vault(vault):
    with pytest.raises(KeyGone):
        vault.load("nobody")


def test_a_failed_save_leaves_nothing_half_written(db, keys, vault):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "Lakshmi")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        vault.save(b, Sensitivity.CONFIDENTIAL)
    assert len(stored(db, "d1")) == 1  # the old row; nothing new and nothing lost


def test_saving_a_smaller_book_drops_what_the_earlier_run_kept(setup, vault):
    first = TokenBook("d1")
    first.token_for(Kind.PERSON, "Lakshmi")
    first.token_for(Kind.PERSON, "Basavaraj")
    vault.save(first, Sensitivity.CONFIDENTIAL)
    second = TokenBook("d1")
    kept = second.token_for(Kind.PERSON, "Basavaraj")
    vault.save(second, Sensitivity.CONFIDENTIAL)
    assert vault.load("d1") == {kept: "Basavaraj"}


def test_saving_for_one_document_leaves_the_others_alone(setup, vault):
    a, b = TokenBook("d1"), TokenBook("d2")
    a.token_for(Kind.PERSON, "Lakshmi")
    tb = b.token_for(Kind.PERSON, "Basavaraj")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    vault.save(a, Sensitivity.CONFIDENTIAL)
    assert vault.load("d2") == {tb: "Basavaraj"}


@pytest.mark.parametrize("kind", [Kind.NUMBER, Kind.CODE])
@pytest.mark.parametrize("written", ["4821 7736 1094", "482177361094", "4821-7736-1094"])
def test_a_twelve_digit_value_a_detector_called_a_number_is_kept_masked(
    setup, vault, kind, written
):
    # A detector may label an Aadhaar as NUMBER or CODE; the vault must not trust the label.
    b = TokenBook("d1")
    t = b.token_for(kind, written)
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[t] == "XXXX-XXXX-1094"


def test_a_number_that_is_not_twelve_digits_is_kept_as_it_is(setup, vault):
    b = TokenBook("d1")
    t = b.token_for(Kind.NUMBER, "9876543210")
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[t] == "9876543210"


def test_the_kind_of_an_entry_cannot_be_changed_in_the_database(setup, vault, db):
    b = TokenBook("d1")
    b.token_for(Kind.PAN, "ABCDE5678F")
    vault.save(b, Sensitivity.RESTRICTED)
    with closing(db.connect()) as conn, conn:
        conn.execute("UPDATE vault SET kind = 'EMAIL'")
    with pytest.raises(InvalidTag):
        vault.load("d1")


def test_a_value_that_is_not_valid_text_is_refused_without_quoting_it(setup, vault):
    b = TokenBook("d1")
    b.token_for(Kind.PERSON, "Murugan\udcff Selvaraj")
    with pytest.raises(ValueError) as caught:
        vault.save(b, Sensitivity.CONFIDENTIAL)
    error = caught.value
    # UnicodeEncodeError holds the text in `.object`, so it must not be what is raised.
    assert type(error) is ValueError and "Murugan" not in str(error)
    assert error.__context__ is None and error.__cause__ is None


# ---- A full Aadhaar never gets in, whatever kind the finder gave the stretch around it ----


@pytest.mark.parametrize(
    "kind,value,hidden",
    [
        (Kind.PHONE, "+91-90000-00012/3841-2753-5946", "3841-2753-5946"),
        (Kind.EMAIL, "murugan.selvaraj@example.com/384127535946", "384127535946"),
        (Kind.ADDRESS, "No. 5, Gandhi Road, 3841 2753 5946, Madurai", "3841 2753 5946"),
        (Kind.PERSON, "Murugan 384127535946", "384127535946"),
    ],
)
def test_an_aadhaar_inside_a_value_of_another_kind_is_masked(setup, vault, kind, value, hidden):
    b = TokenBook("d1")
    token = b.token_for(kind, value)
    vault.save(b, Sensitivity.RESTRICTED)
    kept = vault.load("d1")[token]
    assert hidden not in kept and hidden.replace(" ", "").replace("-", "") not in kept
    assert "XXXX-XXXX-5946" in kept


def test_the_rest_of_the_value_is_kept_so_it_can_still_be_restored(setup, vault):
    b = TokenBook("d1")
    token = b.token_for(Kind.PHONE, "+91-90000-00012/3841-2753-5946")
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[token].startswith("+91-90000-00012/")


def test_a_twelve_digit_consumer_number_is_kept_whole(setup, vault):
    # Some boards print a consumer number of twelve digits: a restore must give it back.
    b = TokenBook("d1")
    token = b.token_for(Kind.CONSUMER_NO, "384127535946")
    vault.save(b, Sensitivity.CONFIDENTIAL)
    assert vault.load("d1")[token] == "384127535946"


def test_the_masking_does_not_need_a_valid_check_digit(setup, vault):
    # Our fake Aadhaars fail the Verhoeff check by design, and so may a misread one.
    b = TokenBook("d1")
    token = b.token_for(Kind.PHONE, "x 000000000000 y")
    vault.save(b, Sensitivity.RESTRICTED)
    assert "000000000000" not in vault.load("d1")[token]


def test_a_twelve_digit_run_in_the_middle_of_a_longer_number_is_left_alone(setup, vault):
    b = TokenBook("d1")
    token = b.token_for(Kind.PHONE, "9000000012345")  # thirteen digits: not an Aadhaar
    vault.save(b, Sensitivity.RESTRICTED)
    assert vault.load("d1")[token] == "9000000012345"
