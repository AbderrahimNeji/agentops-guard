from langchain_google_genai import ChatGoogleGenerativeAI

from agentops_guard.config import GEMINI_MODEL


def get_llm(temperature: float = 0.0):
    # timeout + retries matter for the "degraded" scenarios
    return ChatGoogleGenerativeAI(model=GEMINI_MODEL, temperature=temperature, timeout=30, max_retries=1)
