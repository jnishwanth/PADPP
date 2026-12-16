"""Presidio's own predefined recognizers, the ones that need no NLP model.

Added after the first run, at the owner's request: Presidio is modular and easy to explain, so it
was measured with more of its own parts turned on. Credit card (with its Luhn check), email,
phone, IBAN, IP address, URL, and the Indian vehicle registration, voter ID and passport.

Not here: Presidio's own Aadhaar and PAN recognizers (the service's own ID rules do those, with
checksums), its date and person recognizers (they need spaCy, which is its own candidate), and its
crypto, MAC and UUID recognizers, which find nothing in a bill or a deed.

They need no NLP artifacts: each is a pattern, and a few have a checksum. So they are called
directly, with none. Presidio's own engine would load a spaCy model to make the artifacts, and
this one would then have to be installed.
"""

import warnings

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.gliner_names import windows

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from presidio_analyzer.predefined_recognizers import (
        CreditCardRecognizer,
        EmailRecognizer,
        IbanRecognizer,
        InPassportRecognizer,
        InVehicleRegistrationRecognizer,
        InVoterRecognizer,
        IpRecognizer,
        PhoneRecognizer,
        UrlRecognizer,
    )

# What each is hidden as: a number with no kind of its own is a NUMBER, a code a CODE.
KINDS = {
    "CREDIT_CARD": Kind.NUMBER,
    "EMAIL_ADDRESS": Kind.EMAIL,
    "PHONE_NUMBER": Kind.PHONE,
    "IBAN_CODE": Kind.CODE,
    "IP_ADDRESS": Kind.CODE,
    "URL": Kind.CODE,
    "IN_VEHICLE_REGISTRATION": Kind.CODE,
    "IN_VOTER": Kind.CODE,
    "IN_PASSPORT": Kind.CODE,
}


class PresidioBuiltins:
    name = "presidio_builtins"

    def __init__(self):
        self.recognizers = [
            CreditCardRecognizer(),
            EmailRecognizer(),
            PhoneRecognizer(),
            IbanRecognizer(),
            IpRecognizer(),
            UrlRecognizer(),
            InVehicleRegistrationRecognizer(),
            InVoterRecognizer(),
            InPassportRecognizer(),
        ]

    def find(self, text: str, language: str) -> list[Finding]:
        found = []
        for start, piece in windows(text):
            flat = piece.replace("\r", " ").replace("\n", " ")
            for recognizer in self.recognizers:
                for result in recognizer.analyze(flat, recognizer.supported_entities, None):
                    kind = KINDS[result.entity_type]
                    found.append(
                        Finding(
                            kind,
                            start + result.start,
                            start + result.end,
                            Source.deterministic,
                            result.score,
                        )
                    )
        return found
