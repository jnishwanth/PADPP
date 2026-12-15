"""Reading text takes memory in proportion to the picture the detector is shown. A page within
the pixel cap must not take more than a few times what an ordinary page does. Each case runs in
a fresh process, because a process's peak memory only ever goes up."""

import subprocess
import sys

import pytest

from tests.ocr_models import MODELS, skip_without_ocr_models
from tests.plugin import REPO

# Peak memory of one page, measured on 2026-12-15 (macOS, Apple silicon): 1,186 MB for an
# ordinary page and 1,147 MB for the largest the caps allow. Before the fix they were about 2,470
# and 3,880 MB. The ceilings leave room for another machine and fail on the old numbers.
CEILINGS_MB = {"ordinary": 1500, "largest": 1500}

_CHILD = """
import resource, sys
import numpy as np
from pathlib import Path
from padpp.readers.document import load_tools, read_document
from padpp.readers.page_images import render_pages
from padpp.readers.limits import Limits
from synthetic.generate import make

def peak_mb():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2**20 if sys.platform == "darwin" else peak / 2**10

if __name__ == "__main__":
    tools = load_tools(Path(sys.argv[2]), models_folder=Path(sys.argv[3]))
    page = render_pages(make("deed_multi_scan", 1).data, "pdf", Limits())[0].pixels()
    if sys.argv[1] == "largest":
        from PIL import Image
        side = (5657, 7071)  # 40 million dots, the pixel cap
        page = np.asarray(Image.fromarray(page).resize(side))
    from padpp.readers.ocr import read_scan_page
    read = read_scan_page(page, 1, tools.ocr_engine, lambda s: None, True)
    print(round(peak_mb()), len(read.words) > 50)
"""


@pytest.mark.parametrize("case", ["ordinary", "largest"])
def test_recognition_stays_under_a_memory_ceiling(case):
    skip_without_ocr_models()
    run = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys; sys.path[:0] = sys.argv[4:]\n" + _CHILD,
            case,
            str(REPO / "config/tools.yaml"),
            str(MODELS),
            *sys.path,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )
    peak, read_something = run.stdout.split()
    assert read_something == "True"
    assert int(peak) < CEILINGS_MB[case], f"{case}: peak {peak} MB"
