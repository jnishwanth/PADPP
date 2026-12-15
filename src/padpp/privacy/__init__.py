"""Everything that touches personal data. Importing any part of it runs this first.

The quiet below is set here, and not in the module that happens to load torch first, because it
must come before the first import of torch, from whichever of our modules that is.
"""

import logging
import os

# torch's distributed code logs a note when it is imported, through a handler of torch's own on
# standard error: "Redirects are currently not supported in MacOs". It is not JSON (OBS-1) and
# says nothing about a document. This package is imported before torch is, whichever module of
# ours is imported first, and the level of a logger set before the import survives it.
logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").setLevel(logging.CRITICAL)
# A progress bar is not a JSON line either (OBS-1). The download library reads this when it is
# imported, which is why it is set here and not by calling it (only setup_models.py may import it).
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
