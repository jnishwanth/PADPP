"""One folder per document type. A type's rules never import privacy, gateway, storage or api."""

from padpp.doctypes.eb_bill import EbBill
from padpp.models import DocType

HANDLERS = {DocType.EB_BILL: EbBill()}
