"""How much memory a process used at its peak: its own, the same way on every platform.

`ru_maxrss` cannot be used for a child on Linux. Linux keeps it across fork and exec, so a child
started from a big process, such as a test worker that has loaded the detector models, starts
with that process's peak. A child of an 800 MB parent reports 830 MB while its own peak is 9 MB.
This is why 14 PDF tests failed on Linux at about 1.3 GB: that was the test worker's peak, not
the reader's. `VmHWM` in `/proc/self/status` is the high-water mark of the process's own memory,
and starts again at exec. macOS keeps `ru_maxrss` for each process on its own, in bytes.

`tests/readers/test_memory_measure.py` checks both halves: a real peak is seen, and a parent's
is not.
"""

import contextlib
import os
import resource
import sys
import tempfile
import threading
from pathlib import Path

import psutil

MB = 1e6
# How often the sandbox's children are looked at from outside, when one is stopped before it
# can note its own peak. Looking from outside can only miss a peak, never make one up.
LOOK_SECONDS = 0.005
_FOLDER = "PADPP_TEST_PEAK_FOLDER"


def own_peak_bytes() -> int:
    """The most memory this process has held, counting only its own."""
    if sys.platform == "darwin":
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak = high_water_bytes(os.getpid())
    if peak is None:
        # ru_maxrss here would be the inherited figure this module exists to avoid.
        raise RuntimeError("no VmHWM in /proc/self/status: cannot measure this process's own peak")
    return peak


def high_water_bytes(pid: int) -> int | None:
    """`VmHWM` of a process on Linux: its own peak since it started, or None if unreadable."""
    try:
        with open(f"/proc/{pid}/status") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass  # no /proc, or the process has ended
    return None


def python(script: str) -> list[str]:
    """The command that runs `script` in a fresh Python that can import this repository's code
    (`tests`, `synthetic`), wherever pytest was started from."""
    return [sys.executable, "-c", f"import sys\nsys.path[:0] = {sys.path!r}\n{script}"]


@contextlib.contextmanager
def sandbox_children():
    """The highest own peak, in bytes, of the PDF sandbox's children started inside the block.

    A child that answers notes its own peak just before it answers, so the parent cannot stop
    it first. A child stopped before it answers (a reader over the ceiling) notes nothing, so
    each child is also looked at from outside while the block runs: its `VmHWM` on Linux, which
    keeps a spike between two looks, and its current memory elsewhere. Any other child of this
    process is counted too, which can only make the figure higher, never hide a peak.
    """
    from padpp.readers import sandbox

    seen = _Seen()
    looking = threading.Thread(target=seen.look, daemon=True)
    with tempfile.TemporaryDirectory() as folder:
        os.environ[_FOLDER] = folder  # a spawned child gets the parent's environment
        original, sandbox._work = sandbox._work, _work_noting_peak
        looking.start()
        try:
            yield seen
        finally:
            seen.done.set()
            looking.join()
            sandbox._work = original
            del os.environ[_FOLDER]
            for note in Path(folder).iterdir():
                if note.suffix == ".part":
                    continue  # a child stopped while writing: never whole
                with contextlib.suppress(ValueError):
                    seen.peak = max(seen.peak, int(note.read_text()))


class _Seen:
    def __init__(self):
        self.peak = 0
        self.done = threading.Event()

    def look(self) -> None:
        me = psutil.Process()
        while not self.done.wait(LOOK_SECONDS):
            for child in me.children(recursive=True):
                with contextlib.suppress(psutil.Error):
                    peak = high_water_bytes(child.pid) or child.memory_info().rss
                    self.peak = max(self.peak, peak)


# ---- In the child ----


def _work_noting_peak(pipe, *rest) -> None:
    """The sandbox's own child work, with a pipe that notes the child's peak before it answers."""
    from padpp.readers import sandbox

    sandbox._work(_NotingPipe(pipe), *rest)


class _NotingPipe:
    def __init__(self, pipe):
        self.pipe = pipe

    def send_bytes(self, data: bytes) -> None:
        # A note that cannot be written must not stop the answer: the test would then fail for
        # a reason that is not the reader's. The look from outside still counts this child.
        with contextlib.suppress(OSError, KeyError, RuntimeError):
            folder = Path(os.environ[_FOLDER])
            part = folder / f"{os.getpid()}.part"
            part.write_text(str(own_peak_bytes()))
            part.replace(folder / str(os.getpid()))  # whole or not at all, if the child is stopped
        self.pipe.send_bytes(data)
