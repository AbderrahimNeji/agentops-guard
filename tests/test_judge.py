import pytest

from eval.judge_diagnoses import mentions_runbook, parse_verdict, strip_markers, summarise


def test_parse_verdict_accepts_fenced_json_and_checks_range():
    v = parse_verdict('```json\n{"grounded": 5, "correct": 4, "specific": 3, "pass": true, "reason": "ok"}\n```')
    assert v == {"grounded": 5, "correct": 4, "specific": 3, "pass": True, "reason": "ok"}
    with pytest.raises(ValueError):
        parse_verdict('{"grounded": 9, "correct": 4, "specific": 3, "pass": true}')
    with pytest.raises(ValueError):
        parse_verdict("no json here")


def test_blinding_and_runbook_mention():
    assert strip_markers("[offline] Closest runbook: disk_full.") == "Closest runbook: disk_full."
    assert mentions_runbook("Per the write pipeline failure runbook", "write_pipeline_failure")
    assert not mentions_runbook("disk is full", "write_pipeline_failure")


def test_summary_counts_failures_and_means():
    v = {"grounded": 4, "correct": 2, "specific": 3, "pass": False, "reason": ""}
    rows = [{"system": "llm", "verdict": v, "llm_failed": False, "names_runbook": True},
            {"system": "llm", "verdict": {**v, "correct": 4, "pass": True}, "llm_failed": False, "names_runbook": False},
            {"system": "llm", "verdict": None, "llm_failed": True, "names_runbook": False}]
    s = summarise(rows, "llm")
    assert (s["n"], s["judged"], s["llm_failed"], s["pass"], s["names_runbook"], s["correct"]) == (3, 2, 1, 1, 1, 3)
