"""Measure the finished service and write evaluation/REPORT.md.

    uv run python -m evaluation.run                 rules only (both LLMs are the mock)
    uv run python -m evaluation.run --with-llm      also once with the LLM in the settings

Every template in synthetic/ is made with ten new seeds (101 to 110), so none of these documents
was seen while the rules were written. Each one goes through the service as it really runs:
upload, the pipeline, and the vault, which a privileged user reads to get the real values back.
The held-out bill (samples/heldout/bill.pdf and bill.truth.json), when present, is scored on a
row of its own, and so is each document in samples/unseen/: fifteen documents, one or more for
each category in the brief, in layouts the rules were not written for (see its README). These
are summed apart from the synthetic templates, because a score on documents like the ones the
rules were written for says little about a document that is not.

`--with-llm` uses the LLM set in the environment (.env or the shell). Both zones are pointed at
`PADPP_LOCAL_LLM_URL`, so that every document's gaps go to that one model, Splash, whatever its
level. Nothing is sent to an outside service unless you set such a URL yourself.

The detector models come from PADPP_MODELS_FOLDER (default `models/`). Without them the service
does not call any LLM, by design, and the report says so at the top: a run without the models
is not the measure of the finished system.

Only counts, scores and times are written: no value from any document, real or fake, is put in
the report.
"""

import argparse
import base64
import json
import os
import secrets
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from evaluation.score import PrecisionRecall, field_scores, leak_rate, pii_scores
from synthetic.common import Truth
from synthetic.generate import TEMPLATES, make

REPO = Path(__file__).resolve().parents[1]
SEEDS = range(101, 111)
HELDOUT = REPO / "samples" / "heldout"
UNSEEN = REPO / "samples" / "unseen"
REPORT = Path(__file__).resolve().parent / "REPORT.md"
ROLES = ("VIEWER", "PRIVILEGED", "ADMIN")


@dataclass
class Row:
    template: str
    seed: int | None
    status: str  # completed, or the reason it was not
    document_type: str = ""
    expected_type: str = ""
    sensitivity: str = ""
    expected_sensitivity: str = ""  # the least it should be; set only for samples/unseen
    fields: dict[str, bool] = field(default_factory=dict)
    pii: dict[str, PrecisionRecall] = field(default_factory=dict)
    leak_in_llm_text: float | None = None  # None: no text was made for an LLM
    leak_in_prompts: float = 0.0
    prompts: int = 0
    pages: int = 0
    steps_ms: dict[str, int] = field(default_factory=dict)
    total_ms: int = 0
    llm_used: bool = False
    warnings: list[str] = field(default_factory=list)


class Recorder:
    """Wraps a provider and keeps every prompt sent through it, to check them for leaks."""

    def __init__(self, provider, prompts: list[str]):
        self._provider = provider
        self._prompts = prompts
        self.name = provider.name
        self.zone = provider.zone

    def complete(self, prompt: str, schema: dict, timeout: float):
        self._prompts.append(prompt + json.dumps(schema))
        return self._provider.complete(prompt, schema, timeout)


def _key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def _environment(folder: Path, with_llm: bool) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PADPP_")}
    env.update(_dotenv(REPO / ".env"))
    env.update({k: v for k, v in os.environ.items() if k.startswith("PADPP_")})
    # A data folder and keys of its own, so a run never touches the service's real data.
    env.update(
        PADPP_DATA_FOLDER=str(folder / "data"),
        PADPP_MASTER_KEY=_key(),
        PADPP_FINGERPRINT_KEY=_key(),
        **{f"PADPP_{role}_KEY": f"{role.lower()}-{secrets.token_urlsafe(16)}" for role in ROLES},
    )
    for name in ("URL", "MODEL", "KEY"):
        env.pop(f"PADPP_EXTERNAL_LLM_{name}", None)
        if not with_llm:
            env.pop(f"PADPP_LOCAL_LLM_{name}", None)
        elif f"PADPP_LOCAL_LLM_{name}" in env:
            env[f"PADPP_EXTERNAL_LLM_{name}"] = env[f"PADPP_LOCAL_LLM_{name}"]
    return env


def _dotenv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    found = {}
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            found[name.strip()] = value.strip()
    return found


def _service(env: dict[str, str]):
    from padpp.services import _providers_from, build_services
    from padpp.settings import Settings

    settings = Settings.from_env(env)
    prompts: list[str] = []
    providers = {z: Recorder(p, prompts) for z, p in _providers_from(settings).items()}
    services = build_services(settings, providers=providers)
    return services, prompts


def _process(services, prompts, data: bytes, name: str, truth: Truth, template, seed) -> Row:
    from padpp.api.uploads import accept
    from padpp.pipeline import Pipeline, StepFailed
    from padpp.readers.base import ReadError
    from padpp.results import rehydrate

    row = Row(template, seed, "completed", expected_type=truth.doc_type)
    before = len(prompts)
    started = time.monotonic()
    try:
        document_id = accept(services, data, name).document_id
        result = Pipeline(services).process(document_id)
    except ReadError as error:
        row.status = f"not read ({error.code})"
        return row
    except StepFailed as crash:
        row.status = f"failed in {crash.step} ({crash.error})"
        return row
    row.total_ms = int((time.monotonic() - started) * 1000)
    row.document_type = str(result.document_type)
    row.sensitivity = str(result.sensitivity)
    row.steps_ms = {step["step"]: step.get("ms", 0) for step in result.trace}
    row.pages = next((s.get("pages", 0) for s in result.trace if s["step"] == "read"), 0)
    row.llm_used = any(s.get("used") for s in result.trace if s["step"] == "llm")
    row.warnings = [issue.code for issue in result.warnings]
    restored = rehydrate(result, services.vault.load(document_id)).to_json()
    row.fields = field_scores(restored, truth)
    if result.clean_text is not None:
        hidden = []
        spellings = result.clean_text.spellings
        for token, (kind, value) in result.clean_text.originals.items():
            hidden += [(str(kind), v) for v in {value, *spellings.get(token, ())}]
        row.pii = pii_scores(hidden, truth)
        row.leak_in_llm_text = leak_rate(result.clean_text.text, truth)
    sent = prompts[before:]
    row.prompts = len(sent)
    row.leak_in_prompts = leak_rate("\n".join(sent), truth) if sent else 0.0
    return row


def _truth_from(path: Path) -> Truth:
    # Amounts are read as Decimals, as the generator's own are: a float 135.0 is never "135.00".
    raw = json.loads(path.read_text("utf-8"), parse_float=Decimal)
    pii = [tuple(pair) for pair in raw.get("pii", [])]
    return Truth(raw["doc_type"], raw["fields"], pii, list(raw.get("lookalikes", [])))


def _unseen() -> list[tuple[Path, Truth, str, bool]]:
    """Each document in samples/unseen, its truth, the least level it should get, and whether
    its fields are scored (`fields: null` in the truth says not)."""
    found = []
    for path in sorted(UNSEEN.glob("*.truth.json")):
        stem = path.name.removesuffix(".truth.json")
        documents = [
            p
            for p in UNSEEN.iterdir()
            if p.name.startswith(f"{stem}.") and p != path and p.suffix != ".py"
        ]
        if len(documents) != 1:
            continue
        raw = json.loads(path.read_text("utf-8"), parse_float=Decimal)
        scored = raw.get("fields") is not None
        pii = [tuple(pair) for pair in raw.get("pii", [])]
        truth = Truth(raw["doc_type"], raw["fields"] or {}, pii, list(raw.get("lookalikes", [])))
        found.append((documents[0], truth, raw["sensitivity"], scored))
    return found


def run_mode(with_llm: bool, seeds=SEEDS) -> tuple[list[Row], dict]:
    with tempfile.TemporaryDirectory(prefix="padpp-eval-") as folder:
        folder = Path(folder)
        env = _environment(folder, with_llm)
        services, prompts = _service(env)
        ready = services.finder.ready
        rows = []
        for template in TEMPLATES:
            for seed in seeds:
                sample = make(template, seed)
                rows.append(
                    _process(
                        services, prompts, sample.data, sample.name, sample.truth, template, seed
                    )
                )
                print(f"  {template} {seed}: {rows[-1].status}", file=sys.stderr)
        held = HELDOUT / "bill.pdf"
        if held.exists() and (HELDOUT / "bill.truth.json").exists():
            truth = _truth_from(HELDOUT / "bill.truth.json")
            rows.append(
                _process(
                    services, prompts, held.read_bytes(), "bill.pdf", truth, "heldout_bill", None
                )
            )
        for path, truth, least, scored in _unseen():
            row = _process(
                services, prompts, path.read_bytes(), path.name, truth, f"unseen/{path.stem}", None
            )
            row.expected_sensitivity = least
            if not scored:
                row.fields = {}
            rows.append(row)
            print(f"  unseen/{path.stem}: {row.status}", file=sys.stderr)
        calls = _llm_calls(services)
        info = {
            "models_ready": ready,
            "llm": env.get("PADPP_LOCAL_LLM_MODEL") if with_llm else None,
            "calls": calls,
        }
        if hasattr(services, "close"):
            services.close()
        shutil.rmtree(folder / "data", ignore_errors=True)
    return rows, info


def _llm_calls(services) -> list[dict]:
    with closing(services.db.connect()) as conn:
        rows = conn.execute(
            "SELECT document_id, model, zone, policy, input_tokens, output_tokens, ms, outcome "
            "FROM llm_calls"
        ).fetchall()
    keys = (
        "document_id",
        "model",
        "zone",
        "policy",
        "input_tokens",
        "output_tokens",
        "ms",
        "outcome",
    )
    return [dict(zip(keys, row, strict=True)) for row in rows]


# ---- The report ----


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def _accuracy(rows: list[Row]) -> tuple[int, int]:
    right = sum(sum(r.fields.values()) for r in rows)
    return right, sum(len(r.fields) for r in rows)


def _section(
    title: str, rows: list[Row], info: dict, price_in: float | None, price_out: float | None
) -> list[str]:
    out = [f"## {title}", ""]
    out.append(f"- Detector models loaded: **{'yes' if info['models_ready'] else 'NO'}**")
    out.append(f"- LLM: {info['llm'] or 'the mock (answers nothing, sends nothing)'}")
    done = [r for r in rows if r.status == "completed"]
    out.append(f"- Documents: {len(rows)}, completed {len(done)}")
    failed = Counter(r.status for r in rows if r.status != "completed")
    for status, count in failed.most_common():
        out.append(f"  - {count} {status}")
    out += [
        "",
        "### Field accuracy by template",
        "",
        "| Template | Docs | Type right | Fields right | Accuracy | LLM used in |",
        "|---|---|---|---|---|---|",
    ]
    by_template = defaultdict(list)
    for r in rows:
        by_template[r.template].append(r)
    for template, group in by_template.items():
        ok = [r for r in group if r.status == "completed"]
        right, total = _accuracy(ok)
        typed = sum(r.document_type == r.expected_type for r in ok)
        used = sum(r.llm_used for r in ok)
        out.append(
            f"| {template} | {len(group)} | {typed}/{len(group)} | {right}/{total} | "
            f"{_pct(right / total if total else None)} | {used} |"
        )
    for label, group in (
        ("all synthetic", [r for r in rows if r.seed is not None]),
        ("all held-out and unseen", [r for r in rows if r.seed is None]),
    ):
        if not group:
            continue
        ok = [r for r in group if r.status == "completed"]
        right, total = _accuracy(ok)
        typed = sum(r.document_type == r.expected_type for r in ok)
        out.append(
            f"| **{label}** | {len(group)} | {typed}/{len(group)} | {right}/{total} | "
            f"**{_pct(right / total if total else None)}** | |"
        )
    out += _unseen_section(rows)

    out += [
        "",
        "### Worst fields",
        "",
        "Fields wrong in the most documents (synthetic seeds only).",
        "",
        "| Template | Field | Wrong in |",
        "|---|---|---|",
    ]
    wrong = Counter()
    for r in done:
        if r.seed is None:
            continue
        for name, ok in r.fields.items():
            if not ok:
                wrong[(r.template, _generic(name))] += 1
    for (template, name), count in wrong.most_common(15):
        out.append(f"| {template} | {name} | {count} |")

    out += [
        "",
        "### Finding personal data, by kind",
        "",
        (
            "Precision: of the values hidden, the share that were personal. Recall: of the "
            "personal values, the share hidden. Counted on the text prepared for the LLM, which "
            "every document that was read gets, a spreadsheet's too (its personal columns are "
            "hidden whole, and about half of the values below are its cells). A run with no "
            "detector models makes no such text, and then nothing is counted. The match is "
            "lenient: a hidden piece of four or more letters and digits inside a personal value "
            "counts that value as caught, and a hidden span that holds one counts as right. The "
            "leak rate below is the strict measure."
        ),
        "",
        "| Kind | Hidden | Right | Personal values | Caught | Precision | Recall |",
        "|---|---|---|---|---|---|---|",
    ]
    totals: dict[str, PrecisionRecall] = {}
    for r in done:
        for kind, pr in r.pii.items():
            totals[kind] = totals.get(kind, PrecisionRecall(0, 0, 0, 0)) + pr
    for kind in sorted(totals):
        pr = totals[kind]
        out.append(
            f"| {kind} | {pr.found} | {pr.right} | {pr.true} | {pr.caught} | "
            f"{_pct(pr.precision)} | {_pct(pr.recall)} |"
        )

    leaks = [r.leak_in_llm_text for r in done if r.leak_in_llm_text is not None]
    sent = [r for r in done if r.prompts]
    out += [
        "",
        "### Leak rate",
        "",
        (
            f"- Text prepared for an LLM: mean {_pct(statistics.mean(leaks) if leaks else None)}, "
            f"worst {_pct(max(leaks) if leaks else None)}, over {len(leaks)} documents. This is "
            "the share of a document's personal values still readable after cleaning, by the "
            "LEAK-1 rule. It is not what was sent: the gateway's last scan blocks what is left."
        ),
        (
            f"- Prompts actually sent: {sum(r.prompts for r in done)} prompts for {len(sent)} "
            f"documents; documents with any personal value in a prompt: "
            f"**{sum(r.leak_in_prompts > 0 for r in done)}**."
        ),
    ]

    out += [
        "",
        "### Time",
        "",
        "Milliseconds per step, median over completed documents.",
        "",
        "| Template | Pages | " + " | ".join(STEPS) + " | total |",
        "|---|---|" + "---|" * (len(STEPS) + 1),
    ]
    for template, group in by_template.items():
        ok = [r for r in group if r.status == "completed"]
        if not ok:
            continue
        cells = [str(int(statistics.median(r.steps_ms.get(s, 0) for r in ok))) for s in STEPS]
        out.append(
            f"| {template} | {int(statistics.median(r.pages for r in ok))} | "
            + " | ".join(cells)
            + f" | {int(statistics.median(r.total_ms for r in ok))} |"
        )

    out += ["", "### LLM calls, tokens and cost", ""]
    out += _calls_section(info["calls"], len(done), price_in, price_out)
    return out


def _unseen_section(rows: list[Row]) -> list[str]:
    """The type and level of each unseen document, against what they should be. A level is
    safe when it is at least the one expected; a lower one would let personal data through."""
    from padpp.models import Sensitivity

    unseen = [r for r in rows if r.template.startswith("unseen/")]
    if not unseen:
        return []
    out = [
        "",
        "### Unseen documents: type and level",
        "",
        (
            "Fifteen documents in layouts the rules were not written for (samples/unseen). A level "
            "is safe when it is at least the expected one."
        ),
        "",
        "| Document | Type | Expected type | Level | Expected level | Fields right |",
        "|---|---|---|---|---|---|",
    ]
    safe = 0
    for r in unseen:
        level = r.sensitivity or "-"
        if r.sensitivity and Sensitivity.from_name(r.sensitivity) >= Sensitivity.from_name(
            r.expected_sensitivity
        ):
            safe += 1
            level = f"{level} (safe)"
        elif r.sensitivity:
            level = f"**{level} (too low)**"
        right, total = _accuracy([r])
        fields = f"{right}/{total}" if total else "not scored"
        kind = r.document_type or r.status
        out.append(
            f"| {r.template.removeprefix('unseen/')} | {kind} | {r.expected_type} | {level} | "
            f"{r.expected_sensitivity} | {fields} |"
        )
    out += ["", f"Level safe for {safe} of {len(unseen)}."]
    return out


def _calls_section(calls: list[dict], documents: int, price_in, price_out) -> list[str]:
    """Lines on the gateway's calls. A call the gateway blocked sent nothing and has no tokens,
    so tokens and cost are counted per call that was sent, never per call asked."""
    if not calls:
        return ["No LLM call was made."]
    blocked = [c for c in calls if c["outcome"].startswith("blocked")]
    sent = [c for c in calls if not c["outcome"].startswith("blocked")]
    tokens_in = sum(c["input_tokens"] for c in sent)
    tokens_out = sum(c["output_tokens"] for c in sent)
    outcomes = Counter(c["outcome"] for c in calls)
    out = [
        f"- Calls: {len(calls)} for {len({c['document_id'] for c in calls})} documents; "
        "outcomes: " + ", ".join(f"{k} {v}" for k, v in outcomes.most_common()),
        f"- {len(blocked)} blocked before anything was sent, {len(sent)} sent",
    ]
    per_call = ""
    if sent:
        per_call = (
            f"; per call sent: {tokens_in / len(sent):.0f} in, {tokens_out / len(sent):.0f} out"
        )
    out.append(f"- Tokens: {tokens_in} in, {tokens_out} out{per_call}")
    timed = [c["ms"] for c in calls if c["outcome"] == "ok"]
    if timed:
        out.append(f"- Seconds per answered call: median {statistics.median(timed) / 1000:.1f}")
    if price_in is not None and price_out is not None:
        cost = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
        each = f"{cost / len(sent):.5f} per call sent, " if sent else ""
        out.append(
            f"- Cost at {price_in} in / {price_out} out per million tokens: {each}"
            f"{cost / max(documents, 1):.5f} per document overall"
        )
    else:
        out.append(
            "- Cost: a local model costs no fee per token. For an external model, run "
            "again with --price-in and --price-out (per million tokens)."
        )
    return out


STEPS = ("read", "classify", "rules", "check", "clean", "llm")


def _generic(name: str) -> str:
    """sellers.1.name becomes sellers.N.name, so a field is counted across documents."""
    return ".".join("N" if part.isdigit() else part for part in name.split("."))


def write_report(
    sections: list[tuple[str, list[Row], dict]], price_in, price_out, seeds=SEEDS
) -> str:
    lines = [
        "# Evaluation report",
        "",
        (
            f"Written by `evaluation/run.py` on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Seeds "
            f"{seeds.start} to {seeds.stop - 1} of every template, made fresh for this run. Numbers "
            "are as measured; nothing here is edited by hand."
        ),
        "",
    ]
    if not any(info["models_ready"] for _, _, info in sections):
        lines += [
            (
                "> **This run had no detector models.** The service then sends nothing to an "
                "LLM and finds less personal data. It is not the measure of the finished "
                "system: run it again where the models are."
            ),
            "",
        ]
    for title, rows, info in sections:
        lines += _section(title, rows, info, price_in, price_out) + [""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--with-llm",
        action="store_true",
        help="also run with the LLM in PADPP_LOCAL_LLM_URL (Splash)",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=len(SEEDS),
        help="how many of the seeds 101 to 110 to use (for a quick try)",
    )
    parser.add_argument("--price-in", type=float, help="price per million input tokens")
    parser.add_argument("--price-out", type=float, help="price per million output tokens")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args(argv)
    seeds = range(SEEDS.start, SEEDS.start + args.seeds)
    sections = []
    print("Rules only", file=sys.stderr)
    rows, info = run_mode(False, seeds)
    sections.append(("Rules only", rows, info))
    if args.with_llm:
        print("With the LLM", file=sys.stderr)
        rows, info = run_mode(True, seeds)
        if not info["llm"]:
            sys.exit("--with-llm needs PADPP_LOCAL_LLM_URL and PADPP_LOCAL_LLM_MODEL")
        sections.append(("With the LLM", rows, info))
    args.out.write_text(
        write_report(sections, args.price_in, args.price_out, seeds) + "\n", "utf-8"
    )
    print(f"Wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
