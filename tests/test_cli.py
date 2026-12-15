import re

import pytest

from padpp.cli import ensure_keys, read_dotenv
from padpp.settings import KEY_NAMES, SettingsError


def test_first_run_makes_a_dotenv_with_random_keys_and_a_private_mode(tmp_path):
    env: dict[str, str] = {}
    made = ensure_keys(env, tmp_path, tmp_path / "data")
    assert made is True
    written = read_dotenv(tmp_path / ".env")
    assert set(written) == set(KEY_NAMES)
    assert env == written
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
    assert len(set(written.values())) == 5  # five different keys
    # What the test in test_operations.py reads back.
    for name, value in re.findall(
        r"^(\w+)=['\"]?(.*?)['\"]?$", (tmp_path / ".env").read_text(), re.MULTILINE
    ):
        assert written[name] == value


def test_a_second_run_reads_the_same_keys(tmp_path):
    first: dict[str, str] = {}
    ensure_keys(first, tmp_path, tmp_path / "data")
    second: dict[str, str] = {}
    assert ensure_keys(second, tmp_path, tmp_path / "data") is False
    assert second == first


def test_keys_already_in_the_environment_are_left_alone(tmp_path):
    env = {name: "x" for name in KEY_NAMES}
    assert ensure_keys(env, tmp_path, tmp_path / "data") is False
    assert not (tmp_path / ".env").exists()


def test_no_new_keys_when_data_already_exists(tmp_path):
    """New keys would make the stored data unreadable, so the service stops instead."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "padpp.db").write_bytes(b"x")
    with pytest.raises(SettingsError, match="PADPP_MASTER_KEY"):
        ensure_keys({}, tmp_path, tmp_path / "data")
    assert not (tmp_path / ".env").exists()


def test_an_empty_data_folder_counts_as_no_data(tmp_path):
    (tmp_path / "data").mkdir()
    assert ensure_keys({}, tmp_path, tmp_path / "data") is True


def test_a_dotenv_missing_a_key_stops_and_names_it(tmp_path):
    (tmp_path / ".env").write_text("PADPP_MASTER_KEY=abc\n")
    env: dict[str, str] = {}
    with pytest.raises(SettingsError, match="PADPP_FINGERPRINT_KEY") as stopped:
        ensure_keys(env, tmp_path, tmp_path / "data")
    assert "abc" not in str(stopped.value)
    assert (tmp_path / ".env").read_text() == "PADPP_MASTER_KEY=abc\n"  # not rewritten


def test_one_key_in_the_environment_means_no_new_keys(tmp_path):
    with pytest.raises(SettingsError):
        ensure_keys({"PADPP_VIEWER_KEY": "x"}, tmp_path, tmp_path / "data")
    assert not (tmp_path / ".env").exists()


def test_the_environment_wins_over_the_dotenv(tmp_path):
    (tmp_path / ".env").write_text("\n".join(f"{n}=from-file" for n in KEY_NAMES))
    env = {"PADPP_VIEWER_KEY": "from-environment"}
    ensure_keys(env, tmp_path, tmp_path / "data")
    assert env["PADPP_VIEWER_KEY"] == "from-environment" and env["PADPP_ADMIN_KEY"] == "from-file"


def test_dotenv_lines(tmp_path):
    (tmp_path / ".env").write_text(
        "# a comment\n\nA=1\nB='two words'\nC=\"x=y\"\n  D = 4 \nbad line\nE=\n"
    )
    assert read_dotenv(tmp_path / ".env") == {
        "A": "1",
        "B": "two words",
        "C": "x=y",
        "D": "4",
        "E": "",
    }
