"""The memory tests are only as good as their measure: it must see a child's own peak, and
never its parent's (see tests/readers/memory.py)."""

import subprocess

from tests.readers.memory import MB, python

_TOUCH = """
def touch(megabytes):
    held = bytearray(megabytes * 2**20)
    held[::4096] = b"\\x01" * len(range(0, len(held), 4096))  # so the pages are really used
    return held
"""

_CHILD = (
    _TOUCH
    + """
import sys
from tests.readers.memory import own_peak_bytes
held = touch(int(sys.argv[1]))
print(own_peak_bytes())
"""
)

_PARENT = (
    _TOUCH
    + f"""
import subprocess
from tests.readers.memory import python
held = touch(400)
for megabytes in (0, 300):
    print(subprocess.run([*python({_CHILD!r}), str(megabytes)], capture_output=True, text=True,
                         check=True).stdout.strip())
"""
)


def test_a_child_of_a_big_parent_reports_its_own_peak_and_sees_a_real_one():
    run = subprocess.run(python(_PARENT), capture_output=True, text=True, check=True, timeout=60)
    idle, busy = (int(line) / MB for line in run.stdout.split())
    assert idle < 200, f"the parent's 400 MB showed up in an idle child: {idle:.0f} MB"
    assert busy > 300, f"a child that used 300 MiB reported only {busy:.0f} MB"
