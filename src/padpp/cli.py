"""`uv run padpp`: the API on one port and the worker beside it, from one command.

The first time, in an empty place, it makes its own random keys and keeps them in `.env`. After
that it only reads them. It never makes new keys when it finds stored data, because keys made
now could not open it.
"""

import base64
import multiprocessing
import os
import secrets
import signal
import sys
from pathlib import Path

import uvicorn

from padpp.api.app import create_app
from padpp.gateway.providers.demo import DEMO_FILE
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
from padpp.setup_models import (
    CHITRAGUPTA_FOLDER,
    GLINER_FOLDER,
    OCR_LOG_NAME,
    ModelsUnavailable,
    ensure_models,
)
from padpp.worker import run_worker

STARTUP_FAILED = 2
# What the service cannot do without each model, said in the log at startup.
_NO_DETECTION = "no_pii_detection_so_nothing_is_sent_to_an_llm"
MISSING_EFFECT = {
    GLINER_FOLDER: _NO_DETECTION,
    CHITRAGUPTA_FOLDER: _NO_DETECTION,
    OCR_LOG_NAME: "scans_and_images_fail_with_ocr_unavailable",
}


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
    # The demo LLM's prompts (gateway/providers/demo.py) are kept for one run only.
    (settings.data_folder / DEMO_FILE).unlink(missing_ok=True)

    try:
        ensure_models(settings.models_folder)
    except ModelsUnavailable as error:
        # The service goes on: without the detector models, no document goes to an LLM.
        log_event("models_unavailable", "warning", error=type(error).__name__)
        for name in error.missing:
            log_event("model_missing", "warning", model=name, effect=MISSING_EFFECT[name])

    try:
        services = build_services(settings)
        app = create_app(services)
    except Exception as error:  # noqa: BLE001 - the type of the error, never its message
        log_event("startup_failed", "error", step="build_services", error=type(error).__name__)
        return STARTUP_FAILED

    worker = start_worker(settings)
    log_event("started", port=settings.port)
    try:
        # No uvicorn log config and no access log: its lines are plain text, and ours are JSON.
        uvicorn.run(app, host=settings.host, port=settings.port, log_config=None, access_log=False)
    except KeyboardInterrupt:
        pass  # Ctrl-C is how a person stops the service. It is not an error.
    finally:
        # Stopping now. A second Ctrl-C has nothing left to stop, and it does come: the terminal
        # signals the whole process group and `uv run` passes on its own copy. Ignored until the
        # worker is gone, so it cannot print a traceback; then the old rule is put back.
        before = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            worker.terminate()
            worker.join(10)
            if worker.is_alive():
                worker.kill()
        finally:
            signal.signal(signal.SIGINT, before)
    return 0


def start_worker(settings: Settings):
    """The worker, in a process of its own.

    `spawn` starts a fresh Python that shares nothing with this one. It is not `subprocess`: it
    runs our own code, not another program. Ctrl-C is ignored while it starts, and a process
    started that way keeps ignoring it until the worker sets its own rule, so a Ctrl-C at that
    moment cannot print a traceback. This process gets its own handler back.
    """
    process = multiprocessing.get_context("spawn").Process(
        target=run_worker, args=(settings, os.getpid()), name="padpp-worker"
    )
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        process.start()
    finally:
        signal.signal(signal.SIGINT, before)
    return process


if __name__ == "__main__":
    sys.exit(main())
