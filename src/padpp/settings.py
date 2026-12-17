"""Every setting, read once from environment variables (see .env.example).

The keys are secrets, so an error here names the setting and never shows its value, and
printing the settings shows no key.
"""

import base64
import binascii
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# The five keys. Without all of them the service does not start.
MASTER = "PADPP_MASTER_KEY"
FINGERPRINT = "PADPP_FINGERPRINT_KEY"
VIEWER = "PADPP_VIEWER_KEY"
PRIVILEGED = "PADPP_PRIVILEGED_KEY"
ADMIN = "PADPP_ADMIN_KEY"
KEY_NAMES = (MASTER, FINGERPRINT, VIEWER, PRIVILEGED, ADMIN)

KEY_BYTES = 32
PACKAGED_CONFIG = Path(__file__).resolve().parents[2] / "config"


class SettingsError(ValueError):
    """A setting is missing or wrong. The message names it and never says its value."""

    def __init__(self, setting: str, problem: str):
        super().__init__(f"{setting} {problem}")
        self.setting = setting


@dataclass(frozen=True)
class Settings:
    master_key: bytes = field(repr=False)
    fingerprint_key: bytes = field(repr=False)
    viewer_key: str = field(repr=False)
    privileged_key: str = field(repr=False)
    admin_key: str = field(repr=False)
    data_folder: Path = Path("data")
    config_folder: Path = PACKAGED_CONFIG
    models_folder: Path = Path("models")
    host: str = "127.0.0.1"
    port: int = 8080
    keep_originals_hours: int = 24
    keep_vault_days: int = 30
    # Results (tokens and masks) are kept until erasure unless this is set: the right period
    # depends on what they are used for, which the operator knows and the code does not.
    keep_results_days: int | None = None
    # How long one job may run. The PDF reader has its own, shorter limit in a child process.
    job_seconds: int = 300
    local_llm_url: str | None = None
    local_llm_model: str | None = None
    local_llm_key: str | None = field(default=None, repr=False)
    external_llm_url: str | None = None
    external_llm_model: str | None = None
    external_llm_key: str | None = field(default=None, repr=False)
    # A zone with no model set up uses a mock that keeps each prompt it is sent (providers/demo.py).
    demo_llm: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        keys = {name: _required(env, name) for name in KEY_NAMES}
        roles = [keys[VIEWER], keys[PRIVILEGED], keys[ADMIN]]
        if len(set(roles)) != len(roles):
            # A shared key would give the lower role the higher one's power.
            raise SettingsError(ADMIN, "and the other role keys must all be different")
        for zone in ("LOCAL", "EXTERNAL"):
            # An address with no model name would send requests no server can answer.
            if _optional(env, f"PADPP_{zone}_LLM_URL") and not _optional(
                env, f"PADPP_{zone}_LLM_MODEL"
            ):
                raise SettingsError(
                    f"PADPP_{zone}_LLM_MODEL", f"is needed with PADPP_{zone}_LLM_URL"
                )
        return cls(
            master_key=_random_bytes(keys[MASTER], MASTER),
            fingerprint_key=_random_bytes(keys[FINGERPRINT], FINGERPRINT),
            viewer_key=keys[VIEWER],
            privileged_key=keys[PRIVILEGED],
            admin_key=keys[ADMIN],
            data_folder=Path(env.get("PADPP_DATA_FOLDER") or "data"),
            config_folder=Path(env.get("PADPP_CONFIG_FOLDER") or PACKAGED_CONFIG),
            models_folder=Path(env.get("PADPP_MODELS_FOLDER") or "models"),
            host=env.get("PADPP_HOST") or "127.0.0.1",
            port=_whole(env, "PADPP_PORT", 8080),
            keep_originals_hours=_whole(env, "PADPP_KEEP_ORIGINALS_HOURS", 24),
            keep_vault_days=_whole(env, "PADPP_KEEP_VAULT_DAYS", 30),
            keep_results_days=_optional_whole(env, "PADPP_KEEP_RESULTS_DAYS"),
            job_seconds=_whole(env, "PADPP_JOB_SECONDS", 300),
            local_llm_url=_optional(env, "PADPP_LOCAL_LLM_URL"),
            local_llm_model=_optional(env, "PADPP_LOCAL_LLM_MODEL"),
            local_llm_key=_optional(env, "PADPP_LOCAL_LLM_KEY"),
            external_llm_url=_optional(env, "PADPP_EXTERNAL_LLM_URL"),
            external_llm_model=_optional(env, "PADPP_EXTERNAL_LLM_MODEL"),
            external_llm_key=_optional(env, "PADPP_EXTERNAL_LLM_KEY"),
            demo_llm=_optional(env, "PADPP_DEMO_LLM") in ("1", "true", "yes"),
        )


def _required(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise SettingsError(name, "is not set")
    return value


def _optional(env: Mapping[str, str], name: str) -> str | None:
    return (env.get(name) or "").strip() or None


def _random_bytes(value: str, name: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) != KEY_BYTES:
        raise SettingsError(name, f"must be {KEY_BYTES} random bytes written in base64")
    return raw


def _whole(env: Mapping[str, str], name: str, default: int) -> int:
    text = (env.get(name) or "").strip()
    if not text:
        return default
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise SettingsError(name, "must be a whole number above zero")
    return int(text)


def _optional_whole(env: Mapping[str, str], name: str) -> int | None:
    """A whole number above zero, or None when the setting is not given."""
    if not (env.get(name) or "").strip():
        return None
    return _whole(env, name, 0)
