"""LLM access. Two explicit modes:

- online  : GEMINI_API_KEY is set -> Gemini is called.
- offline : no key -> call_llm returns None and agents use their deterministic
            fallback (documented in the README; results are reported per mode).

If the LLM is configured but FAILS (timeout, error), call_llm raises: agents
catch it and mark the incident as degraded, which makes the supervisor refuse
any automatic action (safe degradation).
"""
import os
import threading
import time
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
        max_retries=2,  # transient 503s from the API
    )


# Client-side pacing: the Gemini free tier rejects bursts with HTTP 429.
# Default 4.5 s between calls (~13 requests/min); set GEMINI_MIN_INTERVAL=0 on a paid tier.
_lock = threading.Lock()
_last_call = 0.0


def _pace() -> None:
    global _last_call
    interval = float(os.getenv("GEMINI_MIN_INTERVAL", "4.5"))
    with _lock:
        wait = _last_call + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def call_llm(prompt: str) -> str | None:
    """Return the model text, None in offline mode, or raise on LLM failure."""
    if llm_mode() == "offline":
        return None
    _pace()
    msg = _client().invoke(prompt)
    content = msg.content
    if isinstance(content, list):  # some models return content parts
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)
