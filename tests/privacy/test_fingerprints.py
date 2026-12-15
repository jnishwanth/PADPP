from padpp.models import Kind
from padpp.privacy.fingerprints import LINKABLE, file_fingerprint, fingerprint, id_fingerprints

SECRET = b"s" * 32


def test_one_id_written_other_ways_has_one_fingerprint():
    one = fingerprint(SECRET, Kind.PAN, "ABCDE1234F")
    assert fingerprint(SECRET, Kind.PAN, "abcde 1234f") == one
    assert fingerprint(SECRET, Kind.PAN, " ABCDE-1234-F ") == one


def test_the_kind_and_the_secret_both_change_it():
    one = fingerprint(SECRET, Kind.PHONE, "9876543210")
    assert fingerprint(SECRET, Kind.CONSUMER_NO, "9876543210") != one
    assert fingerprint(b"t" * 32, Kind.PHONE, "9876543210") != one


def test_it_is_a_hex_digest_that_does_not_hold_the_value():
    made = fingerprint(SECRET, Kind.PAN, "ABCDE1234F")
    assert len(made) == 64 and int(made, 16) >= 0
    assert "ABCDE" not in made


def test_a_file_cannot_be_matched_as_an_id():
    # The same bytes, one as a file and one as an ID: the two never meet.
    assert file_fingerprint(SECRET, b"ABCDE1234F") != fingerprint(SECRET, Kind.PAN, "ABCDE1234F")


def test_only_the_kinds_that_name_a_person_link_documents():
    assert LINKABLE == {Kind.PAN, Kind.AADHAAR, Kind.PHONE, Kind.CONSUMER_NO}


def test_id_fingerprints_takes_the_linkable_kinds_and_nothing_else():
    originals = {
        "<PAN_1>": (Kind.PAN, "ABCDE1234F"),
        "<PERSON_1>": (Kind.PERSON, "Murugan"),
        "<ADDRESS_1>": (Kind.ADDRESS, "14 Main St"),
        "<CONSUMER_NO_1>": (Kind.CONSUMER_NO, "1234567890"),
    }
    made = id_fingerprints(SECRET, originals)
    assert made == {
        (Kind.PAN, fingerprint(SECRET, Kind.PAN, "ABCDE1234F")),
        (Kind.CONSUMER_NO, fingerprint(SECRET, Kind.CONSUMER_NO, "1234567890")),
    }
