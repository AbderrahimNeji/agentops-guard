"""Pure-function tests: no model, no LLM, no data download needed."""
import pytest

from agentops_guard.agents.action_agent import parse_actions
from agentops_guard.ml.features import TemplateMatcher, readable
from agentops_guard.rag.retriever import tokens

TEMPLATES = {
    "E5": "Receiving block <*> src: /<*> dest: /<*>",
    "E7": "writeBlock <*> received exception <*>",
    "E22": "BLOCK* NameSystem.allocateBlock:<*>",
}


def test_template_matcher_parses_raw_hdfs_line():
    m = TemplateMatcher(TEMPLATES)
    line = "081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_-16 src: /10.0.0.1:54106 dest: /10.0.0.1:50010"
    assert m.match(line)[0] == "E5"
    assert m.match("081109 203518 143 WARN dfs.DataNode: writeBlock blk_1 received exception java.io.IOException")[0] == "E7"
    assert m.match("something completely different") is None


def test_readable_strips_placeholders():
    assert readable("writeBlock <*> received exception <*>") == "writeBlock received exception"


def test_tokens_split_camel_case():
    assert {"write", "received", "exception"} <= tokens("writeBlock received exception")


def test_parse_actions_accepts_fenced_json_and_caps_at_two():
    text = '```json\n[{"name": "open_ticket", "args": {"target": "x"}}, {"name": "clear_tmp"}, {"name": "throttle_clients"}]\n```'
    acts = parse_actions(text)
    assert [a["name"] for a in acts] == ["open_ticket", "clear_tmp"]


@pytest.mark.parametrize("bad", ["Sure! Restart everything.", '{"name": "x"}', "[1, 2]"])
def test_parse_actions_rejects_non_action_lists(bad):
    with pytest.raises(ValueError):
        parse_actions(bad)
