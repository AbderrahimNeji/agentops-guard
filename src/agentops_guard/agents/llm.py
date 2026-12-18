"""LLM access. Two explicit modes:

- online  : GEMINI_API_KEY is set -> Gemini is called.
- offline : no key -> call_llm returns None and agents use their deterministic
            fallback (documented in the README; results are reported per mode).

If the LLM is configured but FAILS (timeout, error), call_llm raises: agents
catch it and mark the incident as degraded, which makes the supervisor refuse
any automatic action (safe degradation).
"""
import os
from functools import lru_cache

from agentops_guard.config import GEMINI_MODEL


def llm_mode() -> str:
    return "online" if os.getenv("GEMINI_API_KEY") else "offline"


@lru_cache(maxsize=1)
def _client():
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        google_api_key=os.environ["GEMINI_API_KEY"],
        temperature=0.0,
        timeout=30,
        max_retries=1,
    )


def call_llm(prompt: str) -> str | None:
    """Return the model text, None in offline mode, or raise on LLM failure."""
    if llm_mode() == "offline":
        return None
    msg = _client().invoke(prompt)
    content = msg.content
    if isinstance(content, list):  # some models return content parts
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)
