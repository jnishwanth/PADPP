"""What `main` and the worker process do when something goes wrong, or when they are stopped.
Everything on both streams must stay JSON, and no exception's message may appear in it."""

import json
import os
import signal
import types
from pathlib import Path

import pytest

from padpp import cli, worker
from padpp.settings import Settings

SECRET_WORDS = "Murugan Selvaraj"


def lines(capsys) -> list[dict]:
    seen = capsys.readouterr()
    assert seen.out == ""
    return [json.loads(line) for line in seen.err.splitlines()]


@pytest.fixture
def start_in(tmp_path, env, monkeypatch):
    """Run `main` in this process, as if started in an empty folder with these settings."""
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("PADPP_"):
            monkeypatch.delenv(name)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cli, "setup", lambda: None)  # leave the test run's logging alone
    # The models are 2 GB. The tests below are not about fetching them.
    monkeypatch.setattr(cli, "ensure_models", lambda folder: None)
    return tmp_path


class FakeWorker:
    def __init__(self):
        self.stopped = False

    def terminate(self):
        self.stopped = True

    def join(self, _seconds=None):
        pass

    def is_alive(self):
        return False

    def kill(self):
        pass


def test_a_service_that_cannot_be_built_stops_with_a_code_and_no_message(
    start_in, monkeypatch, capsys
):
    def broken(_settings):
        raise ValueError(f"cannot open {SECRET_WORDS}")

    monkeypatch.setattr(cli, "build_services", broken)
    started = []
    monkeypatch.setattr(cli, "start_worker", lambda settings: started.append(1))
    assert cli.main() == 2
    [line] = lines(capsys)
    assert (line["event"], line["level"], line["error"]) == (
        "startup_failed",
        "error",
        "ValueError",
    )
    assert line["step"] == "build_services"
    assert started == []  # no worker is left running with nothing to serve


def test_a_bad_board_file_stops_the_start_in_the_same_way(start_in, env, capsys):
    broken = Path(env["PADPP_CONFIG_FOLDER"]) / "boards" / "broken.yaml"
    broken.write_text(f"board_name: [{SECRET_WORDS}\n")
    assert cli.main() == 2
    out = capsys.readouterr()
    assert SECRET_WORDS not in out.err and out.out == ""
    assert [json.loads(line)["event"] for line in out.err.splitlines()] == ["startup_failed"]


def test_ctrl_c_stops_the_service_quietly(start_in, monkeypatch, capsys):
    fake = FakeWorker()
    monkeypatch.setattr(cli, "start_worker", lambda settings: fake)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.uvicorn, "run", interrupted)
    assert cli.main() == 0
    assert fake.stopped
    events = [line["event"] for line in lines(capsys)]
    assert events[-1] != "startup_failed" and "started" in events


def test_the_worker_ignores_ctrl_c_because_the_parent_stops_it(monkeypatch):
    calls = []
    monkeypatch.setattr(worker.signal, "signal", lambda number, how: calls.append((number, how)))
    monkeypatch.setattr(worker, "setup", lambda: None)
    monkeypatch.setattr(worker, "build_services", lambda settings: (_ for _ in ()).throw(OSError))
    monkeypatch.setattr(worker.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))
    with pytest.raises(SystemExit):
        worker.run_worker(None, 1)
    assert (signal.SIGINT, signal.SIG_IGN) in calls


@pytest.mark.parametrize("crash", [ValueError(SECRET_WORDS), KeyboardInterrupt(), MemoryError()])
def test_a_worker_that_fails_logs_the_type_and_exits_without_a_traceback(
    crash, monkeypatch, capsys
):
    monkeypatch.setattr(worker.signal, "signal", lambda number, how: None)
    monkeypatch.setattr(worker, "setup", lambda: None)

    def broken(settings):
        raise crash

    monkeypatch.setattr(worker, "build_services", broken)
    exits = []

    def leave(code):
        exits.append(code)
        raise SystemExit(code)

    monkeypatch.setattr(worker.os, "_exit", leave)
    with pytest.raises(SystemExit):
        worker.run_worker(None, 1)
    assert exits == [1]
    [line] = lines(capsys)
    assert (line["event"], line["error"]) == ("worker_failed", type(crash).__name__)


def test_the_worker_is_started_with_ctrl_c_ignored_and_the_parent_gets_it_back(monkeypatch):
    """A Ctrl-C while the worker is still starting must not print a traceback either."""
    seen = []

    class Process:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            seen.append(signal.getsignal(signal.SIGINT))

    context = types.SimpleNamespace(Process=Process)
    monkeypatch.setattr(cli.multiprocessing, "get_context", lambda _: context)
    before = signal.getsignal(signal.SIGINT)
    settings = Settings.from_env(
        {
            "PADPP_MASTER_KEY": "A" * 43 + "=",
            "PADPP_FINGERPRINT_KEY": "B" * 43 + "=",
            "PADPP_VIEWER_KEY": "v",
            "PADPP_PRIVILEGED_KEY": "p",
            "PADPP_ADMIN_KEY": "a",
        }
    )
    cli.start_worker(settings)
    assert seen == [signal.SIG_IGN]
    assert signal.getsignal(signal.SIGINT) is before


def test_the_models_are_fetched_at_startup_from_the_models_folder(
    start_in, env, monkeypatch, capsys
):
    asked = []
    monkeypatch.setattr(cli, "ensure_models", asked.append)
    monkeypatch.setattr(cli, "start_worker", lambda settings: FakeWorker())
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setenv("PADPP_MODELS_FOLDER", str(start_in / "m"))
    assert cli.main() == 0
    assert asked == [start_in / "m"]


def test_models_that_cannot_be_fetched_are_logged_and_the_service_still_starts(
    start_in, monkeypatch, capsys
):
    """No model means no LLM call is allowed, but the rules still work."""

    def down(folder):
        raise cli.ModelsUnavailable(f"could not reach the hub for {SECRET_WORDS}")

    monkeypatch.setattr(cli, "ensure_models", down)
    monkeypatch.setattr(cli, "start_worker", lambda settings: FakeWorker())
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    assert cli.main() == 0
    out = capsys.readouterr()
    assert SECRET_WORDS not in out.err and out.out == ""
    events = [json.loads(line) for line in out.err.splitlines()]
    [lost] = [e for e in events if e["event"] == "models_unavailable"]
    assert lost["level"] == "warning" and lost["error"] == "ModelsUnavailable"
    assert "started" in [e["event"] for e in events]


def test_each_missing_model_is_logged_with_what_it_turns_off(start_in, monkeypatch, capsys):
    """A first run without the network must say what will not work, not only that a fetch failed."""

    def down(folder):
        raise cli.ModelsUnavailable("could not fetch", missing=("gliner-pii-large-v1.0", "ocr"))

    monkeypatch.setattr(cli, "ensure_models", down)
    monkeypatch.setattr(cli, "start_worker", lambda settings: FakeWorker())
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    assert cli.main() == 0
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    missing = {e["model"]: e["effect"] for e in events if e["event"] == "model_missing"}
    assert missing == {
        "gliner-pii-large-v1.0": "no_pii_detection_so_nothing_is_sent_to_an_llm",
        "ocr": "scans_and_images_fail_with_ocr_unavailable",
    }


def test_the_demo_llm_file_starts_empty_at_each_start(start_in, monkeypatch, capsys):
    """The demo keeps prompts on disk; holding them only for this run keeps that copy short-lived."""
    from padpp.gateway.providers.demo import DEMO_FILE

    data = Path(os.environ["PADPP_DATA_FOLDER"])
    data.mkdir(parents=True, exist_ok=True)
    (data / DEMO_FILE).write_text('{"prompt": "from an earlier run"}\n')
    monkeypatch.setattr(cli, "ensure_models", lambda folder: None)
    monkeypatch.setattr(cli, "start_worker", lambda settings: FakeWorker())
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    assert cli.main() == 0
    assert not (data / DEMO_FILE).exists()


class InterruptedWhileStopping(FakeWorker):
    """A second Ctrl-C arrives while the service waits for its worker to stop. It happens for
    real: the terminal signals the whole process group, and `uv run` passes its own copy on."""

    def join(self, _seconds=None):
        import time

        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.05)  # Python acts on a signal between instructions


def test_a_second_ctrl_c_while_stopping_prints_no_traceback(start_in, monkeypatch, capsys):
    before = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(cli, "start_worker", lambda settings: InterruptedWhileStopping())
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    assert cli.main() == 0  # a KeyboardInterrupt here would be the traceback
    # The process's own Ctrl-C is back afterwards.
    assert signal.getsignal(signal.SIGINT) is before
