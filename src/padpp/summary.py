"""The summary of a public notice: an LLM's, asked through the gateway, or the first paragraph.

The first paragraph is the fallback whenever the LLM is not asked, cannot be reached, or gives
nothing usable. It is never shown as it was printed when anything in the notice was hidden: it
is made again from the cleaned text, so a name in the first paragraph does not leave by this
field. Whether the notice may go out as written is decided here, by `confirm_public`.
"""

from padpp.confidence import base_confidence
from padpp.gateway.gateway import GapRequest, Outcome
from padpp.models import Sensitivity, Source
from padpp.privacy.clean_text import CleanText
from padpp.privacy.cleaner import DetectionUnavailable, NotPublic, confirm_public
from padpp.results import Shown

# Outcomes in which no provider was reached.
NOT_SENT = (Outcome.blocked_policy, Outcome.blocked_scan, Outcome.blocked_injection)


def write_summary(
    services,
    handler,
    document_id: str,
    level: Sensitivity,
    text: str,
    searched,
    clean_text: CleanText | None,
    hidden: bool,
    kept: Shown,
    record: dict,
) -> Shown:
    """The summary field as it is shown. `kept` is what the rules read from the printed text,
    `hidden` says that something in the text was hidden, and `record` is the trace step."""
    record.update(used=False, model=None, policy=None, outcome="not_asked")
    if clean_text is None:
        # No detector report, so nothing can be vouched for: not even the first paragraph.
        return Shown(None, 0.0, kept.source, False)
    if hidden:
        paragraph = handler.summary_of(clean_text.text)
        kept = Shown(
            paragraph, kept.confidence if paragraph else 0.0, kept.source, kept.needs_review
        )

    send = clean_text
    if level == Sensitivity.PUBLIC:
        try:
            send = confirm_public(text, searched)
        except (NotPublic, DetectionUnavailable):
            pass  # something was found, so it goes out cleaned like any other text
    spec = next(spec for spec in handler.fields if spec.name == "summary")
    answer = services.gateway.ask(GapRequest(document_id, level, (spec,), send, "summary"))
    record.update(
        used=answer.outcome not in NOT_SENT,
        model=answer.provider,
        policy=answer.policy,
        outcome=str(answer.outcome),
    )
    written = answer.values.get("summary")
    if not written or not written.strip():
        return kept
    source = Source.local_model if answer.zone == "local" else Source.llm
    # An LLM's answer is held at 0.7 and a person is asked to look, as for any LLM answer.
    return Shown(handler.cap_summary(written), base_confidence(source, 1.0), source.value, True)
