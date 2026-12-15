"""A child must not outlive its parent."""

import os
import signal
import subprocess
import sys
import time

import psutil
import pytest

from padpp.readers import sandbox
from padpp.readers.limits import Limits
from tests.readers.test_document import pdf_with_pages

DATA = pdf_with_pages(1)

# ---- 1. A child must not outlive its parent ----

_HELPER = """
import sys
from padpp.readers.limits import Limits
from padpp.readers.sandbox import read_pdf_words
from tests.readers import fakes
from tests.readers.test_document import pdf_with_pages

def main():
    print("ready", flush=True)
    read_pdf_words(fakes.Spinner(), pdf_with_pages(1), Limits(max_seconds=600, max_memory_bytes=10**12))

if __name__ == "__main__":
    main()
"""


def test_a_child_stops_when_its_parent_is_killed():
    helper = subprocess.Popen(
        [sys.executable, "-c", _HELPER], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    try:
        assert helper.stdout.readline().strip() == b"ready"
        deadline = time.monotonic() + 15
        children = []
        while not children and time.monotonic() < deadline:
            children = psutil.Process(helper.pid).children()
            time.sleep(0.1)
        assert children, "the helper never started its child"
        child = children[0]
        time.sleep(0.5)  # let it get into its loop
        os.kill(helper.pid, signal.SIGKILL)
        helper.wait()
        for _ in range(60):
            if not child.is_running() or child.status() == psutil.STATUS_ZOMBIE:
                break
            time.sleep(0.1)
        else:
            child.kill()
            pytest.fail("the child was still running six seconds after its parent was killed")
    finally:
        helper.kill()
        helper.wait()
        helper.stdout.close()


def test_the_child_has_a_processor_time_limit_as_a_backstop():
    assert sandbox.cpu_limit(Limits(max_seconds=30)) == 35
