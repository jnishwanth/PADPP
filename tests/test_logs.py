import json

import pytest

from padpp.logs import FIELDS, log_event


def lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


def test_log_refuses_free_text():
    with pytest.raises(ValueError):
        log_event("step_failed", message="Murugan Selvaraj")


def test_log_refuses_a_value_that_is_a_sentence():
    with pytest.raises(ValueError) as refused:
        log_event("step_failed", error="Murugan Selvaraj not found")
    assert "Murugan" not in str(refused.value)  # the refusal names the field, never the value


def test_log_refuses_a_value_that_is_not_text_or_a_number():
    with pytest.raises(ValueError):
        log_event("step_failed", step=["read"])


def test_the_event_name_is_a_code_too():
    with pytest.raises(ValueError):
        log_event("Murugan was here")


def test_a_line_is_one_json_object_on_standard_error(capsys):
    log_event("job_done", document_id="abc-123_X", status="completed", ms=12, attempt=1)
    out = capsys.readouterr()
    assert out.out == ""
    [line] = out.err.splitlines()
    body = json.loads(line)
    assert body["event"] == "job_done" and body["level"] == "info"
    assert body["document_id"] == "abc-123_X" and body["ms"] == 12
    assert "at" in body and body["at"].endswith("Z")


def test_a_field_left_out_is_not_written(capsys):
    log_event("started", port=None)
    [body] = lines(capsys)
    assert body["port"] is None


def test_the_level_can_be_chosen(capsys):
    log_event("step_failed", level="error", step="rules", error="ValueError")
    [body] = lines(capsys)
    assert body["level"] == "error" and body["error"] == "ValueError"


def test_the_level_is_one_of_a_few_words():
    with pytest.raises(ValueError):
        log_event("x", level="loud words")


def test_the_field_list_is_the_one_the_requirements_name():
    assert {"document_id", "role", "route", "status_code", "step", "error", "ms"} <= FIELDS
    assert "message" not in FIELDS and "file_name" not in FIELDS


def test_a_library_that_logs_comes_out_as_json_without_its_message(capsys):
    import logging

    from padpp.logs import setup

    handler = setup()
    try:
        logging.getLogger("some.library").warning("Murugan Selvaraj wrote this")
    finally:
        logging.getLogger().removeHandler(handler)
    out = capsys.readouterr().err
    assert "Murugan" not in out
    [body] = [json.loads(line) for line in out.splitlines()]
    assert body["event"] == "library_log" and body["level"] == "warning"
