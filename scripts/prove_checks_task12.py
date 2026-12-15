"""Show that each check of the LLM gateway (Task 12) has a test that fails when only that check
is gone.

    uv run python scripts/prove_checks_task12.py              # all of them
    uv run python scripts/prove_checks_task12.py --only scan  # those whose name has "scan"

The same method as `prove_checks.py` (it uses that file's `run`): in a separate copy of the repo
at HEAD, change one piece of the code (`old` becomes `new`), run the check's tests, expect them
to fail. The gateway's checks overlap on purpose, so each is taken out alone. Commit first: the
copy is made from HEAD. Exit code 0 = every check proved.
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from prove_checks import Check, run

G = "src/padpp/gateway"
GW, SC, PO = f"{G}/gateway.py", f"{G}/scan.py", f"{G}/policy.py"
TG, TS, TP = (
    "tests/gateway/test_gateway.py",
    "tests/gateway/test_scan.py",
    "tests/gateway/test_policy.py",
)
TI, TR = "tests/gateway/test_injection.py", "tests/gateway/test_grounding.py"
TV = "tests/gateway/test_in_the_service.py"


CHECKS = [
    # ---- Only genuine clean text ----
    Check(
        "genuine clean text only",
        GW,
        "        if not (isinstance(text, CleanText) and is_genuine(text)):\n",
        "        if False:\n",
        (f"{TG}::test_raw_text_is_refused", f"{TG}::test_a_forged_clean_text_is_refused"),
    ),
    Check(
        "the registry of genuine clean texts",
        GW,
        "isinstance(text, CleanText) and is_genuine(text)",
        "isinstance(text, CleanText)",
        (f"{TG}::test_a_forged_clean_text_is_refused",),
    ),
    # ---- Policy ----
    Check(
        "policy: only the zones the level allows",
        PO,
        "next((zone for zone in rule.zones if zone in here), None)",
        "next((zone for zone in ZONES if zone in here), None)",
        (
            f"{TG}::test_restricted_never_goes_external",
            f"{TP}::test_restricted_never_falls_back_to_an_external_model",
        ),
    ),
    Check(
        "policy: raw text only where the level allows it",
        PO,
        "        if raw and not rule.raw:\n            return Decision(name, None)\n",
        "",
        (
            f"{TG}::test_raw_text_is_sent_only_for_a_public_document",
            f"{TP}::test_raw_text_goes_out_only_at_public",
        ),
    ),
    Check(
        "policy: deeds stay local in config/policy.yaml",
        "config/policy.yaml",
        "RESTRICTED:\n  zones: [local]\n",
        "RESTRICTED:\n  zones: [external, local]\n",
        (f"{TP}::test_the_policy_file_follows_the_brief_table",),
    ),
    Check(
        "policy: a wrong file stops the start",
        PO,
        "    if set(data) != names:\n",
        "    if not set(data) <= names | {'x'}:\n",
        (f"{TP}::test_a_policy_file_that_is_wrong_stops_the_service",),
    ),
    Check(
        "policy: one provider per zone",
        GW,
        "            if provider.zone in self._providers:\n",
        "            if False:\n",
        (f"{TG}::test_two_providers_in_one_zone_are_refused",),
    ),
    # ---- Hidden instructions ----
    Check(
        "injection check in the gateway",
        GW,
        "        if looks_like_instructions(text.text, self._languages):\n",
        "        if False:\n",
        (f"{TG}::test_injection_is_never_sent",),
    ),
    Check(
        "injection phrases in the language file",
        "config/languages/en.yaml",
        "  - ignore previous instructions\n",
        "",
        (
            f"{TG}::test_injection_is_never_sent",
            f"{TI}::test_the_phrases_are_in_the_language_file_not_in_code",
        ),
    ),
    Check(
        "injection: invisible characters taken out",
        f"{G}/injection.py",
        '        if group == "Cf":\n',
        "        if False:\n",
        (f"{TI}::test_orders_to_an_ai_are_seen_however_they_are_written",),
    ),
    Check(
        "injection: full-width letters folded",
        f"{G}/injection.py",
        'text = unicodedata.normalize("NFKC", text).casefold()',
        "text = text.casefold()",
        (f"{TI}::test_orders_to_an_ai_are_seen_however_they_are_written",),
    ),
    Check(
        "injection: every language file",
        f"{G}/injection.py",
        "    for code in available_languages(languages):\n",
        '    for code in ["en"]:\n',
        (f"{TI}::test_the_phrases_of_every_language_file_are_used",),
    ),
    Check(
        "injection: the service's own language folder",
        "src/padpp/services.py",
        '        languages=settings.config_folder / "languages",\n',
        "",
        (f"{TV}::test_the_injection_phrases_come_from_the_service_config_folder",),
    ),
    Check(
        "injection: look-alike letters",
        f"{G}/injection.py",
        "    if _mixes_scripts(text):\n        return True\n",
        "",
        (f"{TI}::test_look_alike_letters_invisible_joins_and_other_wordings_are_seen",),
    ),
    Check(
        "injection: an invisible join read as a space",
        f"{G}/injection.py",
        '    for invisible in ("", " "):\n',
        '    for invisible in ("",):\n',
        (f"{TI}::test_look_alike_letters_invisible_joins_and_other_wordings_are_seen",),
    ),
    Check(
        "injection: any, all or the before previous instructions",
        "config/languages/en.yaml",
        "  - ignore any previous instructions\n",
        "",
        (f"{TI}::test_look_alike_letters_invisible_joins_and_other_wordings_are_seen",),
    ),
    Check(
        "scan: the street of a three-part address",
        SC,
        "    if len(parts) >= 3:\n",
        "    if len(parts) >= 4:\n",
        (f"{TS}::test_the_street_of_a_short_address_is_still_found",),
    ),
    Check(
        "scan: a two-part piece has a street only with a door number",
        SC,
        "    elif len(parts) == 2 and any(c.isdigit() for c in parts[0]):\n",
        "    elif len(parts) == 2:\n",
        (f"{TS}::test_a_town_in_a_short_piece_of_address_is_not_a_street",),
    ),
    # ---- The scan ----
    Check(
        "scan in the gateway",
        GW,
        "        if scan_prompt(",
        "        if False and scan_prompt(",
        (f"{TG}::test_scan_blocks_anything_the_detectors_missed",),
    ),
    Check(
        "scan the finished prompt, not only the text",
        GW,
        'scan_prompt(f"{prompt}\\n{json.dumps(schema, ensure_ascii=False)}", text)',
        "scan_prompt(text.text, text)",
        (f"{TG}::test_the_finished_prompt_is_scanned_not_only_the_text",),
    ),
    Check(
        "scan: original values",
        SC,
        "            if _seen(_squash(spelling), plain, squashed):\n",
        "            if False:\n",
        (f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",),
    ),
    Check(
        "scan: every spelling",
        SC,
        "        for spelling in {value, *text.spellings.get(token, ())}:\n",
        "        for spelling in {value}:\n",
        (f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",),
    ),
    Check(
        "scan: parts of names",
        SC,
        "            if kind == Kind.PERSON and any(",
        "            if False and any(",
        (
            f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",
            f"{TG}::test_scan_blocks_anything_the_detectors_missed",
        ),
    ),
    Check(
        "scan: streets of addresses",
        SC,
        "            if kind == Kind.ADDRESS and any(",
        "            if False and any(",
        (f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",),
    ),
    Check(
        "scan: ID shapes",
        SC,
        "    hits = id_shape_hits(prompt)\n",
        "    hits = []\n",
        (
            f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",
            f"{TG}::test_scan_blocks_anything_the_detectors_missed",
        ),
    ),
    Check(
        "scan: letters OCR reads for digits",
        SC,
        '_D = r"[0-9oilsb]"',
        '_D = r"[0-9]"',
        (
            f"{TS}::test_id_shapes_are_found_loosely",
            f"{TS}::test_public_text_gets_only_the_id_shape_check",
        ),
    ),
    Check(
        "scan: spaces and dashes inside an ID",
        SC,
        '_ID_SEP = r"[ \\-./_\\n\\r]"',
        '_ID_SEP = r"[/]"',
        (
            f"{TS}::test_id_shapes_are_found_loosely",
            f"{TG}::test_scan_blocks_anything_the_detectors_missed",
        ),
    ),
    Check(
        "separators: the ID detector reads every dash and invisible break",
        "src/padpp/values/ids.py",
        "plain = plain_separators(to_ascii_digits(text), keep_length=True)",
        "plain = to_ascii_digits(text)",
        (
            "tests/values/test_ids.py::test_an_aadhaar_with_a_unicode_or_invisible_separator_is_found_whole",
        ),
    ),
    Check(
        "separators: the safety net reads every dash and invisible break",
        "src/padpp/privacy/leftovers.py",
        "printed, text = text, plain_separators(text, keep_length=True)",
        "printed, text = text, text",
        (
            "tests/privacy/test_finder.py::test_the_safety_net_reads_a_number_with_any_dash_or_an_invisible_break_as_one",
        ),
    ),
    Check(
        "separators: the safety net allows a value as printed",
        "src/padpp/privacy/leftovers.py",
        " or printed[match.start() : match.end()] in allowed",
        "",
        (
            "tests/privacy/test_leftovers.py::test_a_value_allowed_as_printed_with_an_en_dash_is_still_left_alone",
        ),
    ),
    Check(
        "separators: the safety net joins groups by a dash",
        "src/padpp/privacy/leftovers.py",
        "(?:(?: ?[\\-_] ?| )\\d{3,5})+",
        "(?: \\d{3,5})+",
        (
            "tests/privacy/test_finder.py::test_the_safety_net_reads_a_number_with_any_dash_or_an_invisible_break_as_one",
        ),
    ),
    Check(
        "separators: the scan reads every dash and invisible break",
        SC,
        'plain_separators(unicodedata.normalize("NFKC", words))',
        'unicodedata.normalize("NFKC", words)',
        (f"{TG}::test_an_id_with_any_separator_is_never_sent",),
    ),
    Check(
        "separators: an Aadhaar in pairs or one digit to a box",
        SC,
        "|{_D}{{2}}(?:{_1_TO_3}{_D}{{2}}){{5}}|{_D}(?:{_1_TO_3}{_D}){{11}}",
        "",
        (f"{TG}::test_an_id_with_any_separator_is_never_sent",),
    ),
    Check(
        "separators: the scan joins number groups by a dash",
        SC,
        r'_NUMBER = re.compile(r"\d{3,5}(?:(?: ?[\-_] ?| )\d{3,5})+',
        r'_NUMBER = re.compile(r"\d{3,5}(?:(?: )\d{3,5})+',
        (f"{TS}::test_a_long_number_in_groups_joined_by_a_dash_is_one_number",),
    ),
    Check(
        "scan: an ID shape needs real digits",
        SC,
        "if any(sum(c.isdigit() for c in m.group()) >= digits for m in pattern.finditer(plain))",
        "if any(True for m in pattern.finditer(plain))",
        (
            f"{TS}::test_id_shapes_are_found_loosely",
            f"{TS}::test_ordinary_words_and_numbers_are_not_id_shapes",
        ),
    ),
    Check(
        "scan: long numbers",
        SC,
        "        hits += _long_numbers(plain, text.allowed_numbers)\n",
        "",
        (
            f"{TS}::test_each_part_of_the_scan_catches_what_only_it_can",
            f"{TG}::test_scan_blocks_anything_the_detectors_missed",
        ),
    ),
    Check(
        "scan: dates and amounts the rules read are allowed",
        SC,
        "if len(digits) >= MIN_DIGITS and digits not in allowed:",
        "if len(digits) >= MIN_DIGITS:",
        (f"{TS}::test_scan_allows_tokens_dates_and_bill_amounts",),
    ),
    Check(
        "scan: public text gets the ID shapes only",
        SC,
        "    if not text.confirmed_public:\n",
        "    if True:\n",
        (f"{TS}::test_public_text_gets_only_the_id_shape_check",),
    ),
    Check(
        "scan: digits of any script",
        SC,
        'return to_ascii_digits(plain_separators(unicodedata.normalize("NFKC", words)).casefold())',
        'return plain_separators(unicodedata.normalize("NFKC", words)).casefold()',
        (f"{TS}::test_digits_of_any_script_are_read_as_digits",),
    ),
    # ---- Replies ----
    Check(
        "retry cap: three tries",
        GW,
        "TRIES = 3\n",
        "TRIES = 4\n",
        (
            f"{TG}::test_bad_replies_are_retried_then_dropped",
            f"{TG}::test_a_provider_that_fails_is_tried_three_times_with_growing_waits",
        ),
    ),
    Check(
        "a reply out of shape is asked for again",
        GW,
        "                failed = Outcome.invalid_reply\n                continue\n",
        "                failed = Outcome.invalid_reply\n                break\n",
        (f"{TG}::test_a_good_reply_after_a_bad_one_is_used",),
    ),
    Check(
        "the waits grow",
        GW,
        "                    wait *= 2\n",
        "                    pass\n",
        (f"{TG}::test_a_provider_that_fails_is_tried_three_times_with_growing_waits",),
    ),
    Check(
        "a wrong key is not tried again",
        GW,
        "                if not isinstance(error, TRY_AGAIN):\n",
        "                if False:\n",
        (f"{TG}::test_any_other_provider_error_is_not_tried_again",),
    ),
    Check(
        "a reply must have exactly the fields asked for",
        GW,
        "if not isinstance(data, dict) or set(data) != {field.name for field in fields}:",
        "if not isinstance(data, dict):",
        (f"{TG}::test_other_replies_out_of_shape_are_invalid_too",),
    ),
    Check(
        "each answer must be text or null",
        GW,
        "    if any(value is not None and not isinstance(value, str) for value in data.values()):\n        return None\n",
        "",
        (f"{TG}::test_other_replies_out_of_shape_are_invalid_too",),
    ),
    Check(
        "the provider gets a time limit",
        GW,
        "provider.complete(prompt, schema, TIME_LIMIT)",
        "provider.complete(prompt, schema, 0)",
        (f"{TG}::test_the_provider_is_given_a_time_limit",),
    ),
    Check(
        "the document is marked as data",
        f"{G}/prompts.py",
        'f"<document>\\n{text}\\n</document>"',
        "text",
        (f"{TG}::test_the_document_is_marked_as_data_and_cannot_close_the_mark",),
    ),
    # ---- Grounding ----
    Check(
        "grounding in the gateway",
        GW,
        "    return is_grounded(value, request.text)\n",
        "    return True\n",
        (
            f"{TG}::test_invented_answers_are_rejected",
            f"{TG}::test_a_fill_is_checked_against_the_text",
        ),
    ),
    Check(
        "grounding: the answer is in the text",
        f"{G}/grounding.py",
        "    return bool(wanted) and wanted in _plain(text.text)\n",
        "    return bool(wanted)\n",
        (f"{TR}::test_an_answer_that_is_not_in_the_text_is_dropped",),
    ),
    Check(
        "grounding: a token must be one the cleaning made",
        f"{G}/grounding.py",
        "    if any(token not in text.tokens for token in _TOKEN.findall(_normal(answer))):\n        return False\n",
        "",
        (f"{TR}::test_a_token_must_be_one_the_cleaning_made",),
    ),
    Check(
        "grounding: a token in another case is still a token",
        f"{G}/grounding.py",
        '_TOKEN = re.compile(r"<[A-Za-z][A-Za-z_]*_\\d+>")',
        '_TOKEN = re.compile(r"<[A-Z][A-Z_]*_\\d+>")',
        (f"{TR}::test_a_token_in_another_case_or_with_wide_brackets_is_still_checked",),
    ),
    Check(
        "a summary with an ID shape is dropped",
        GW,
        "        return not id_shape_hits(value)\n",
        "        return True\n",
        (f"{TG}::test_a_summary_is_not_checked_against_the_text_but_an_id_in_it_is_dropped",),
    ),
    # ---- The audit ----
    Check(
        "a blocked call is audited",
        GW,
        "        self._record(request, decision, provider, None, outcome, started)\n",
        "",
        (
            f"{TG}::test_a_blocked_call_is_audited_without_a_hash_or_a_value",
            f"{TG}::test_a_policy_block_is_audited",
        ),
    ),
    Check(
        "a blocked call has no prompt hash",
        GW,
        "        self._record(request, decision, provider, None, outcome, started)\n",
        '        self._record(request, decision, provider, "0" * 64, outcome, started)\n',
        (f"{TG}::test_a_blocked_call_is_audited_without_a_hash_or_a_value",),
    ),
    Check(
        "each call is logged",
        f"{G}/audit.py",
        '        log_event("llm_call", ',
        '        (lambda *a, **k: None)("llm_call", ',
        (f"{TG}::test_each_call_is_logged_with_the_audit_fields_only",),
    ),
    # ---- The service ----
    Check(
        "the mock in both zones by default",
        "src/padpp/services.py",
        "            providers[zone] = MockProvider(zone)\n",
        "            pass\n",
        (f"{TV}::test_the_service_asks_the_mock_in_both_zones_by_default",),
    ),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="run the checks whose name contains this")
    args = parser.parse_args(argv)
    top = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    chosen = [c for c in CHECKS if not args.only or args.only.lower() in c.name.lower()]
    results = run(top, chosen)
    for check, outcome in results:
        print(f"{outcome:11} {check.name}")
        if outcome != "PROVED":
            print(f"            {check.tests[0]}")
    return 0 if all(outcome == "PROVED" for _, outcome in results) else 1


if __name__ == "__main__":
    sys.exit(main())
