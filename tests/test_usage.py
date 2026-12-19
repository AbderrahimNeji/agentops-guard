from types import SimpleNamespace

from agentops_guard.agents import llm


def test_usage_is_counted_per_thread(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-key")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL", "0")
    fake = SimpleNamespace(invoke=lambda p: SimpleNamespace(content="ok", usage_metadata={"input_tokens": 120, "output_tokens": 30}))
    monkeypatch.setattr(llm, "_client", lambda: fake)
    with llm.track_usage() as u:
        llm.call_llm("a")
        llm.call_llm("b")
    assert u == {"calls": 2, "input_tokens": 240, "output_tokens": 60}
    llm.call_llm("outside any scope")  # not counted, no error
