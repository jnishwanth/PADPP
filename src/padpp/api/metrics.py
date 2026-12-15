"""The numbers at GET /metrics, in the plain-text form that monitoring tools read.

They are counts and nothing else: no ID, no value, no name. The counters are kept in the
database, so a restart does not reset them and an erased document does not take its count away.
"""

from padpp.services import Services

COUNTS = (
    ("documents_completed", 'padpp_documents_total{status="completed"}', "Documents processed"),
    ("documents_failed", 'padpp_documents_total{status="failed"}', "Documents that failed"),
    ("redactions", "padpp_redactions_total", "Personal values hidden"),
)


def render(services: Services) -> str:
    counts = services.documents.counts()
    lines = []
    for name, metric, help_text in COUNTS:
        family = metric.split("{")[0]
        if f"# TYPE {family} counter" not in lines:
            lines += [f"# HELP {family} {help_text}", f"# TYPE {family} counter"]
        lines.append(f"{metric} {counts.get(name, 0)}")
    lines += [
        "# HELP padpp_llm_calls_total Calls to an LLM",
        "# TYPE padpp_llm_calls_total counter",
        f"padpp_llm_calls_total {services.documents.llm_calls()}",
    ]
    return "\n".join(lines) + "\n"
