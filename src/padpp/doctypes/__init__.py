"""One folder per document type. A type's rules never import privacy, gateway, storage or api.

`HANDLERS` lists the types, as handlers that have read no file: importing this package opens no
config. The service gets its own handlers, made from its config folder, by `handlers_for`, and
nothing else makes them. A new type adds itself to `HANDLERS` (one line), and if it has config of
its own it gives itself a `for_config(folder)` method that `handlers_for` calls.
"""

from pathlib import Path

from padpp.doctypes.base import missing_hooks
from padpp.doctypes.eb_bill import EbBill
from padpp.doctypes.public_notice import PublicNotice
from padpp.doctypes.sale_deed import SaleDeed
from padpp.doctypes.structured import StructuredData
from padpp.models import DocType

HANDLERS = {
    DocType.EB_BILL: EbBill.unloaded(),
    DocType.SALE_DEED: SaleDeed(),
    DocType.PUBLIC_NOTICE: PublicNotice(),
    DocType.STRUCTURED_DATA: StructuredData(),
}


def handlers_for(config: Path) -> dict:
    """Every document type, made to read this config folder (boards, labels, words).

    A type that reads no config is passed through as it is. The registry is not changed, and no
    other folder is looked in, so a stray `./config` cannot be picked up by mistake. A handler
    that lacks an optional part (it does not inherit `Handler`) stops the service here, at start,
    rather than in the middle of a document.
    """
    for handler in HANDLERS.values():
        if lacking := missing_hooks(handler):
            raise TypeError(f"{type(handler).__name__} lacks {', '.join(lacking)}")
    return {
        doc_type: handler.for_config(config) if hasattr(handler, "for_config") else handler
        for doc_type, handler in HANDLERS.items()
    }
