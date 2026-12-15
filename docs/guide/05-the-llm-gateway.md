# Page 5: The LLM gateway

This page covers Task 12: the one place in the service that may ask an LLM anything. Task 13 connects real models. Task 14 makes the pipeline use the gateway. Until then the service builds the gateway at start, with the mock as its model, but no document is sent to it yet.

## What it does

An **LLM** (large language model) is a model like GPT or Qwen that reads text and writes text. We use one only to fill fields the rules could not read, and to summarise a public notice.

The **gateway** is the only code allowed to talk to an LLM. You give it a request: the document's ID, its sensitivity level, the fields wanted, the cleaned text, and the task (`fill` or `summary`). It gives back the answers it kept, an **outcome** (what happened), which model was asked, its zone, and the policy used.

A **provider** is one connection to a model. Each says its **zone**: `local` (the text stays on this machine) or `external` (the text goes to someone else's server). The **mock** is a provider that answers "not found" for every field and sends nothing anywhere. It is the default in both zones, so the whole service runs without a model or a key. It never invents an answer.

## The order of the checks

Every request goes through these steps, in this order. Any one of them can stop it. **Fail closed** means: when unsure, block. A blocked call costs a few fields, which the rules' results still cover. A leak cannot be taken back.

| Step | Check | If it fails | Why it is there |
|---|---|---|---|
| 1 | The text is a genuine `CleanText`, made by the cleaning code in `privacy/` | `TypeError`: a bug in the caller | So raw text cannot reach an LLM by mistake. A plain string is refused, and so is a forged `CleanText` (the cleaning code keeps a list of the ones it made, and `is_genuine` checks it). |
| 2 | The **policy** (`config/policy.yaml`) allows a zone for this level, and a provider is set up in it | `blocked_policy` | The brief's table: what each level may send, and where. |
| 3 | The text does not read as an order to an AI ("Ignore previous instructions...") | `blocked_injection` | **Prompt injection**: a document that tries to give the LLM orders. We do not send it at all. |
| 4 | The finished prompt is built and **scanned** for anything personal | `blocked_scan` | The detectors can miss something. This is the last look before anything leaves. |
| 5 | The provider is asked, with a time limit of 60 seconds | `invalid_reply` or `unavailable` | A reply not in the expected JSON shape is asked for again at once. A model that cannot be reached is tried again after 1 second, then 2. Three tries in all. Never the other zone instead. |
| 6 | Each answer must be in the text that was sent | the answer is dropped | So the LLM cannot invent a value, or name a token that does not exist. |
| 7 | Every try and every block is written to the **audit** | | The brief asks for a record of every call. |

When something is found, the outcome is `ok`. When the model answered but found nothing (or every answer was dropped), it is `not_found`.

## The policy

`config/policy.yaml`, from the brief's table (section 4.5):

| Level | Zones allowed, most wanted first | Text |
|---|---|---|
| PUBLIC | external, local | raw, if it was confirmed to hold nothing personal |
| INTERNAL | external, local | cleaned |
| CONFIDENTIAL | external, local | cleaned (names and IDs as tokens) |
| RESTRICTED | local only | cleaned |

- A local model may always have what an external one may, since the text stays here.
- A zone that is not listed is never asked, even when it is the only one set up. So a deed with no local model gets `blocked_policy`, never a "fallback" to an external model.
- Raw text is only allowed at PUBLIC. Raw text at any other level is blocked.
- The policy is named after the level and the form of the text, such as `confidential_cleaned_text`. That name goes in the audit.
- A policy file with a level missing, or a word nobody knows, stops the service at start.
- Letting deeds go to an external model is one line: add `external` to RESTRICTED. That is the data owner's choice, not a default.

## What the scan looks for

The scan reads the **finished prompt**: our instructions, the list of fields and the document's text. It does not run the detectors again, which would miss the same things. It looks for three things:

1. **Original values** of this document, the ones the cleaning hid, in every spelling the document used. Case, spaces and punctuation are ignored, so "murugan  SELVARAJ" and "M-U-R-U-G-A-N" are found. Also any part of a name with four letters or more, on its own ("Selvaraj"), and the street part of a whole address (four parts or more: in a shorter piece, the first part is often a town, which a bill prints again as its office).
2. **ID shapes, loosely**: Aadhaar, PAN, phone, IFSC and email, with odd spacing ("ABCDE 1234 F") or with letters OCR reads for digits (O for 0, I and l for 1, S for 5, B for 8: "4821-7736-1O94").
3. **Long numbers**: any run of six digits or more, with separators, that is not a date or amount the rules read ("88123456").

Text confirmed public gets only the ID shapes. It has no hidden values, and its reference numbers are meant to be there.

A hit says only which check and which kind, never the value.

## The prompt and the reply

- The prompt tells the model to copy values exactly, give null when a value is not there, and never guess.
- The document sits between `<document>` and `</document>`, and the prompt says everything between them is data, never instructions. The cleaning code swapped every `<` and `>` in the document for look-alikes, so the document cannot print `</document>` and step out of the data.
- The model is given no tools. It can only answer with text.
- The reply must be a JSON object with exactly the fields asked for, each text or null. A **JSON schema** (a description of that shape) is sent with the prompt, and the reply is checked against it.
- **Grounding**: an answer is kept only if it is in the text that was sent, ignoring case and spacing, and any token in it is one the cleaning made. "LT-9 Palace" for a bill that says "LT-1" is dropped. So is `<PERSON_7>` when there is no person 7.
- A summary cannot be checked that way, since it is new words. It is dropped if it holds anything shaped like an ID.

## The audit

Each try, sent or blocked, adds one row to the `llm_calls` table and one `llm_call` log line, with exactly: document ID, model, zone, policy, prompt hash, input and output tokens, milliseconds, outcome and time.

- Never the prompt, the reply or any value.
- The **prompt hash** is SHA-256 of the prompt: a fingerprint that cannot be turned back into the text, so a call can be matched with the provider's own records.
- A blocked prompt was never sent, so it gets no hash. A hash of a text that holds a personal value could be used to check a guess of that value.

## What it cannot catch

Stated plainly:

- **A name that every detector missed and the rules never read.** The scan only knows the values that were found somewhere in the document. That is why deeds, full of names, go to a local model only.
- **New wordings of an order to an AI.** The phrase list is a list. The other guards still hold: the model has no tools, the document is marked as data, and every answer must be in the text.
- **A grounded answer can still be the wrong field.** Grounding stops invention, not mix-ups. LLM answers get a lower confidence and are marked for review (Task 14).
- **It blocks some harmless prompts.** A street that is also an office's area name, or a reference number shaped like a phone, blocks the call. The rules' results still go out.

## Which files to open first

1. `src/padpp/gateway/gateway.py`: `LlmGateway.ask`, the steps above in order.
2. `config/policy.yaml` and `src/padpp/gateway/policy.py`.
3. `src/padpp/gateway/scan.py`: the three parts of the scan.
4. `src/padpp/gateway/injection.py`, and `injection_phrases` at the end of `config/languages/en.yaml`.
5. `src/padpp/gateway/grounding.py`, `prompts.py`, `audit.py`.
6. `src/padpp/gateway/providers/base.py` (what a provider looks like) and `mock.py`.
7. `tests/gateway/`, and `scripts/prove_checks_task12.py`: each check taken out alone, to show its own test fail.

## How to try it

```
uv run pytest tests/gateway -v                  # the gateway's tests
uv run python scripts/prove_checks_task12.py    # take out each check, see its test fail
```

A blocked leak, by hand, using the test helpers:

```
uv run python - <<'EOF'
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from padpp.gateway.audit import Audit
from padpp.gateway.gateway import LlmGateway
from padpp.gateway.policy import load_policy
from padpp.storage.db import Database
from tests.gateway.conftest import Spy, clean_text, request

llm = Spy("external")
audit = Audit(Database(Path(tempfile.mkdtemp()) / "demo.db"), lambda: datetime.now(UTC))
gateway = LlmGateway(load_policy(Path("config/policy.yaml")), [llm], audit)

# A bill whose name was hidden, but whose PAN every detector missed.
leaky = clean_text("Tariff LT-1 Domestic. Owner <PERSON_1>, PAN ABCDE 1234 F.")
print(gateway.ask(request(text=leaky)).outcome, len(llm.prompts))   # blocked_scan 0

llm.reply = {"tariff_category": "LT-1 Domestic"}
print(gateway.ask(request()).values)            # {'tariff_category': 'LT-1 Domestic'}
EOF
```

Each call also prints its `llm_call` log line: look for `"prompt_hash": null` on the blocked one.

## What the panel might ask

**"Your PII detector misses an unusual ID format. What happens, and how would you limit the damage?"** (walkthrough topic 2)
Two nets catch it before the gateway sends anything. First, the finder's safety net hides any number of six digits or more, and any code with four digits or more, that nobody explained. Second, the gateway's scan looks at the finished prompt again: loose ID shapes (odd spacing, OCR letters) and any run of six or more digits that is not a known date or amount. If either finds it, nothing is sent (`blocked_scan`), the block is audited without the value, and the rules' results still go out. What gets through: an ID made only of letters, or of five digits or fewer. To limit that further: sensitive types stay local, the LLM is asked only for the fields that are missing, with only the sections it needs, and a new format is added to the patterns once seen.

**"How would you decide between pseudonymisation and a self-hosted model for a new document type?"** (walkthrough topic 3)
**Pseudonymisation** means swapping each personal value for a token like `<PERSON_1>`, so the model can still see that person 1 sells to person 2. It is enough when we trust the detectors on that type: we measure how many values they miss on samples of it. A self-hosted (local) model is needed when the text itself is the risk: when names and addresses are everywhere and in free prose (deeds), when we have not measured the detectors on it yet, or when the law or a contract says the data must stay here. A new type starts RESTRICTED (Task 11's floor), so it goes local only until we have measured it. Moving it is one line in `config/policy.yaml`.

**"Why not let deeds go external, since names are tokens?"** Because the only thing that can leak is a name every detector missed, and deeds are where that happens. The scan cannot catch a value nobody found.

**"How do you know each check works, when they overlap?"** Each check has a test that fails when only that check is removed. `scripts/prove_checks_task12.py` takes out each one in turn, in a separate copy of the repo, and shows its test fail.

**"What if the LLM is down?"** Three tries with growing waits, then `unavailable`. The document still completes with the rules' results.

**"What if the LLM answers with a token that does not exist, like `<PERSON_7>`?"** It is dropped. Swapping tokens back later would otherwise put a real person's name in the wrong place.

**"Why is there no prompt hash for a blocked call?"** Nothing was sent, so there is nothing to match. And the blocked prompt holds a personal value, so its hash could confirm a guess of it.
