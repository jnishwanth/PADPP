"""The layouts measure: the bills are split as samples/layouts/README.md fixes, and a run with
the LLM refuses to start without a local model, so the mock cannot pass for one."""

import pytest

from evaluation import layouts


def test_bills_01_to_05_are_dev_06_to_10_test_and_the_held_out_bill_held_out():
    groups = {pdf.stem: layouts._group(pdf) for pdf, _truth in layouts._bills()}
    assert [s for s, g in groups.items() if g == "dev"] == [
        "01_msedcl",
        "02_tsspdcl",
        "03_kseb",
        "04_pvvnl",
        "05_wbsedcl",
    ]
    assert sum(g == "test" for g in groups.values()) == 5
    assert groups["bill"] == "held-out"


def test_with_llm_stops_before_any_bill_without_a_local_model(monkeypatch):
    monkeypatch.setattr(layouts, "_environment", lambda folder, with_llm: {})
    monkeypatch.setattr(layouts, "run", lambda with_llm: pytest.fail("a bill was read"))
    with pytest.raises(SystemExit, match="PADPP_LOCAL_LLM_URL"):
        layouts.main(["--with-llm"])
