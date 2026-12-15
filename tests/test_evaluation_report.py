"""The LLM section of the evaluation report. Tokens and cost are per call that was sent: a call
the gateway blocked sent nothing and has no tokens, so it must not be in the divisor."""

from evaluation.run import _calls_section


def call(outcome, tokens_in=0, tokens_out=0, document="d1", ms=100):
    return {
        "document_id": document,
        "model": "m",
        "zone": "local",
        "policy": "p",
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "ms": ms,
        "outcome": outcome,
    }


def test_tokens_are_divided_by_the_calls_that_were_sent_not_by_blocked_ones():
    calls = [call("blocked_scan", document=f"b{i}") for i in range(10)]
    calls.append(call("not_found", 733, 46, document="sent"))
    text = "\n".join(_calls_section(calls, 80, None, None))
    assert "Calls: 11 for 11 documents" in text
    assert "10 blocked before anything was sent" in text
    assert "1 sent" in text
    assert "733 in, 46 out" in text
    # One call was sent: the average per call sent is the call itself, not 733 / 11.
    assert "per call sent: 733 in, 46 out" in text


def test_cost_is_per_sent_call_and_per_document_overall():
    calls = [call("blocked_scan", document=f"b{i}") for i in range(3)]
    calls += [call("ok", 1000, 100, document="a"), call("ok", 3000, 300, document="b")]
    text = "\n".join(_calls_section(calls, 10, 1.0, 2.0))
    # 4000 in at 1.0 and 400 out at 2.0 per million: 0.0048 over 2 sent calls, 10 documents.
    assert "0.00240 per call sent" in text
    assert "0.00048 per document overall" in text


def test_a_run_where_everything_was_blocked_says_so_and_does_not_divide_by_zero():
    calls = [call("blocked_scan"), call("blocked_policy", document="d2")]
    text = "\n".join(_calls_section(calls, 5, 1.0, 1.0))
    assert "0 sent" in text
    assert "Tokens: 0 in, 0 out" in text


def test_no_calls_at_all():
    assert _calls_section([], 5, None, None) == ["No LLM call was made."]
