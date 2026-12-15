import base64
from pathlib import Path

import pytest

from padpp.settings import Settings, SettingsError


def test_settings_come_from_the_environment(env):
    settings = Settings.from_env(env | {"PADPP_PORT": "9090"})
    assert settings.data_folder == Path(env["PADPP_DATA_FOLDER"])
    assert settings.config_folder == Path(env["PADPP_CONFIG_FOLDER"])
    assert settings.port == 9090
    assert settings.master_key == base64.b64decode(env["PADPP_MASTER_KEY"])
    assert len(settings.fingerprint_key) == 32
    assert settings.viewer_key == env["PADPP_VIEWER_KEY"]


def test_the_defaults(env):
    for name in ("PADPP_DATA_FOLDER", "PADPP_CONFIG_FOLDER"):
        env.pop(name)
    settings = Settings.from_env(env)
    assert settings.port == 8080
    assert settings.host == "127.0.0.1"
    assert (settings.keep_originals_hours, settings.keep_vault_days) == (24, 30)
    assert settings.config_folder.name == "config" and (settings.config_folder / "boards").is_dir()
    assert settings.local_llm_url is None and settings.external_llm_url is None


@pytest.mark.parametrize(
    "name",
    ["MASTER", "FINGERPRINT", "VIEWER", "PRIVILEGED", "ADMIN"],
)
def test_a_missing_key_is_named(env, name):
    del env[f"PADPP_{name}_KEY"]
    with pytest.raises(SettingsError, match=f"PADPP_{name}_KEY") as refused:
        Settings.from_env(env)
    assert refused.value.setting == f"PADPP_{name}_KEY"


@pytest.mark.parametrize("name", ["MASTER", "FINGERPRINT", "VIEWER", "PRIVILEGED", "ADMIN"])
def test_an_empty_key_counts_as_missing(env, name):
    env[f"PADPP_{name}_KEY"] = "  "
    with pytest.raises(SettingsError, match=f"PADPP_{name}_KEY"):
        Settings.from_env(env)


@pytest.mark.parametrize("bad", ["not base 64!!", base64.b64encode(b"short").decode()])
def test_the_master_key_must_be_32_bytes_in_base64_and_the_error_never_shows_it(env, bad):
    env["PADPP_MASTER_KEY"] = bad
    with pytest.raises(SettingsError, match="PADPP_MASTER_KEY") as refused:
        Settings.from_env(env)
    assert bad not in str(refused.value)


def test_two_roles_cannot_share_a_key(env):
    env["PADPP_ADMIN_KEY"] = env["PADPP_VIEWER_KEY"]
    with pytest.raises(SettingsError, match="PADPP_ADMIN_KEY") as refused:
        Settings.from_env(env)
    assert env["PADPP_VIEWER_KEY"] not in str(refused.value)


@pytest.mark.parametrize("name", ["PADPP_PORT", "PADPP_KEEP_ORIGINALS_HOURS", "PADPP_JOB_SECONDS"])
def test_a_number_setting_must_be_a_whole_number_above_zero(env, name):
    for bad in ("many", "0", "-3", "1.5"):
        with pytest.raises(SettingsError, match=name):
            Settings.from_env(env | {name: bad})


def test_the_llm_settings_are_read_in_pairs(env):
    settings = Settings.from_env(
        env
        | {
            "PADPP_LOCAL_LLM_URL": "http://localhost:11434/v1",
            "PADPP_LOCAL_LLM_MODEL": "small",
            "PADPP_EXTERNAL_LLM_URL": "https://example.invalid/v1",
            "PADPP_EXTERNAL_LLM_MODEL": "big",
            "PADPP_EXTERNAL_LLM_KEY": "k",
        }
    )
    assert settings.local_llm_url == "http://localhost:11434/v1"
    assert settings.local_llm_model == "small" and settings.local_llm_key is None
    assert settings.external_llm_key == "k"


def test_the_settings_do_not_print_their_keys(env):
    settings = Settings.from_env(env)
    shown = repr(settings) + str(settings)
    for name in ("MASTER", "FINGERPRINT", "VIEWER", "PRIVILEGED", "ADMIN"):
        assert env[f"PADPP_{name}_KEY"] not in shown
