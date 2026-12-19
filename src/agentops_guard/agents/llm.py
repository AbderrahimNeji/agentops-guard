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
from contextlib import contextmanager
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


# Token accounting: per thread, so each incident (one worker thread at a time) gets its own count.
_usage = threading.local()


def start_usage() -> dict:
    """Start counting LLM calls and tokens made from this thread; returns the live counter."""
    _usage.current = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
    return _usage.current


@contextmanager
def track_usage():
    """`with track_usage() as u: ...` then read u["input_tokens"], u["output_tokens"], u["calls"]."""
    acc = start_usage()
    try:
        yield acc
    finally:
        _usage.current = None


def _record(msg) -> None:
    acc = getattr(_usage, "current", None)
    if acc is None:
        return
    meta = getattr(msg, "usage_metadata", None) or {}
    acc["calls"] += 1
    acc["input_tokens"] += int(meta.get("input_tokens", 0) or 0)
    acc["output_tokens"] += int(meta.get("output_tokens", 0) or 0)


def call_llm(prompt: str) -> str | None:
    """Return the model text, None in offline mode, or raise on LLM failure."""
    if llm_mode() == "offline":
        return None
    _pace()
    msg = _client().invoke(prompt)
    _record(msg)
    content = msg.content
    if isinstance(content, list):  # some models return content parts
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)
