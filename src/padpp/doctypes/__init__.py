"""One folder per document type. A type's rules never import privacy, gateway, storage or api."""

import os
from pathlib import Path

from padpp.doctypes.eb_bill import EbBill
from padpp.doctypes.eb_bill.handler import DEFAULT_CONFIG
from padpp.models import DocType


def _config_for_import() -> Path:
    """The config folder to read when this module is imported, before any settings exist.

    The service builds its own handlers from its settings (`build_handlers`), so this one serves
    tools and tests. A copy of the code, as the requirement test EXT-1 makes, has no config folder
    beside it, so the one named by the environment, or the one in the working folder, is used first.
    """
    for named in (os.environ.get("PADPP_CONFIG_FOLDER"), Path.cwd() / "config"):
        if named and (Path(named) / "boards").is_dir():
            return Path(named)
    return DEFAULT_CONFIG


HANDLERS = {DocType.EB_BILL: EbBill.from_config(_config_for_import())}
