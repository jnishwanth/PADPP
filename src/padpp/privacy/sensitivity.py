"""How sensitive a document is. The type sets a floor and what we found can only raise it."""

from padpp.models import DocType, Kind, Sensitivity

# The least a type can be. A deed and an unknown document are RESTRICTED before anyone looks inside.
FLOOR = {
    DocType.PUBLIC_NOTICE: Sensitivity.PUBLIC,
    DocType.STRUCTURED_DATA: Sensitivity.INTERNAL,
    DocType.EB_BILL: Sensitivity.CONFIDENTIAL,
    DocType.SALE_DEED: Sensitivity.RESTRICTED,
    DocType.UNKNOWN: Sensitivity.RESTRICTED,
}

# What one more personal value does to a type's floor. A bill is already CONFIDENTIAL.
WHEN_PERSONAL = {
    DocType.PUBLIC_NOTICE: Sensitivity.INTERNAL,
    DocType.STRUCTURED_DATA: Sensitivity.CONFIDENTIAL,
}

# These kinds are the only ones that do not point at a person. A kind not named here counts
# as personal, so a kind added later is on the safe side until someone decides otherwise.
NOT_PERSONAL = {Kind.AMOUNT, Kind.EXTENT, Kind.NUMBER, Kind.CODE, Kind.PINCODE}

# A document holding one of these is RESTRICTED, whatever it is: they are the IDs that the
# law treats most strictly, and the LLM is never given them.
ALWAYS_RESTRICTED = {Kind.AADHAAR, Kind.PAN}


def decide_sensitivity(doc_type: DocType, kinds: set[Kind]) -> Sensitivity:
    """The level for a document of this type in which values of these kinds were found."""
    if kinds & ALWAYS_RESTRICTED:
        return Sensitivity.RESTRICTED
    level = FLOOR[doc_type]
    if kinds - NOT_PERSONAL:
        level = max(level, WHEN_PERSONAL.get(doc_type, level))
    return level
