"""`uv run padpp`: the API on one port and the worker beside it, from one command.

The first time, in an empty place, it makes its own random keys and keeps them in `.env`. After
that it only reads them. It never makes new keys when it finds stored data, because keys made
now could not open it.
"""

import base64
import multiprocessing
import os
import secrets
import sys
from pathlib import Path

import uvicorn

from padpp.api.app import create_app
from padpp.logs import log_event, setup
from padpp.services import build_services
from padpp.settings import (
    ADMIN,
    FINGERPRINT,
    KEY_NAMES,
    MASTER,
    PRIVILEGED,
    VIEWER,
    Settings,
    SettingsError,
)
from padpp.worker import run_worker

STARTUP_FAILED = 2


def read_dotenv(path: Path) -> dict[str, str]:
    """KEY=value lines. Blank lines and lines starting with # are skipped, and so is anything
    that is not a setting. Quotes round a value are removed."""
    found: dict[str, str] = {}
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[name.strip()] = value
    return found


def _new_keys() -> dict[str, str]:
    random_bytes = lambda: base64.b64encode(secrets.token_bytes(32)).decode()
    return {
        MASTER: random_bytes(),
        FINGERPRINT: random_bytes(),
        VIEWER: secrets.token_urlsafe(24),
        PRIVILEGED: secrets.token_urlsafe(24),
        ADMIN: secrets.token_urlsafe(24),
    }


def _has_data(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


def ensure_keys(env: dict[str, str], folder: Path, data_folder: Path) -> bool:
    """Fill `env` with the five keys. Returns True if it made them.

    The environment wins over `.env`. Keys are made only when there is no `.env`, no key in the
    environment and no stored data. Otherwise a key that is missing stops the start, naming it.
    """
    dotenv = folder / ".env"
    none_given = not any(env.get(name) for name in KEY_NAMES)
    if dotenv.exists():
        for name, value in read_dotenv(dotenv).items():
            env.setdefault(name, value)
    elif none_given and not _has_data(data_folder):
        keys = _new_keys()
        # O_EXCL: never overwrite a file that appeared in the meantime. Mode 600: only us.
        descriptor = os.open(dotenv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write("".join(f"{name}={value}\n" for name, value in keys.items()))
        env.update(keys)
        return True
    for name in KEY_NAMES:
        if not env.get(name):
            raise SettingsError(name, "is not set")
    return False


def main() -> int:
    setup()
    env = dict(os.environ)
    try:
        made = ensure_keys(env, Path.cwd(), Path(env.get("PADPP_DATA_FOLDER") or "data"))
        settings = Settings.from_env(env)
    except SettingsError as error:
        # The name of the setting, and never its value.
        log_event("startup_failed", "error", error=error.setting)
        return STARTUP_FAILED
    if made:
        log_event("keys_made", count=len(KEY_NAMES))

    services = build_services(settings)
    # `spawn` starts a fresh Python, which shares nothing with this one. It is not `subprocess`:
    # it runs our own code, not another program.
    worker = multiprocessing.get_context("spawn").Process(
        target=run_worker, args=(settings, os.getpid()), name="padpp-worker"
    )
    worker.start()
    log_event("started", port=settings.port)
    try:
        # No uvicorn log config and no access log: its lines are plain text, and ours are JSON.
        uvicorn.run(
            create_app(services),
            host=settings.host,
            port=settings.port,
            log_config=None,
            access_log=False,
        )
    finally:
        worker.terminate()
        worker.join(10)
        if worker.is_alive():
            worker.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
