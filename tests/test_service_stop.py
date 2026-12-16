"""The real service, started with `padpp`, and stopped the way a person stops it."""

import json
import os
import signal
import subprocess

import pytest

from tests.acceptance.test_operations import Started


@pytest.fixture
def started(tmp_path):
    running = Started(tmp_path)
    yield running
    running.stop()


def stop_with(running: Started, which: int) -> None:
    os.killpg(running.process.pid, which)  # the whole group, as Ctrl-C in a terminal does
    try:
        running.process.wait(20)
    except subprocess.TimeoutExpired:
        pytest.fail("the service did not stop")


@pytest.mark.parametrize("which", [signal.SIGINT, signal.SIGTERM], ids=["ctrl-c", "terminate"])
def test_stopping_the_service_leaves_nothing_but_json_on_either_stream(started, which):
    stop_with(started, which)
    lines = started.log_lines()
    assert lines, "nothing was logged"
    for line in lines:
        try:
            json.loads(line)
        except ValueError:
            # The whole stream, so a rare traceback shows where it came from.
            whole = started.stderr.read_text(errors="replace")[-3000:]
            pytest.fail(f"a line that isn't JSON: {line[:100]!r}\n--- the stream ---\n{whole}")
    assert "Traceback" not in started.stderr.read_text(errors="replace")
