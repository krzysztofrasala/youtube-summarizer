"""Minimal Ollama client (local LLMs) using the REST API — no extra dependencies."""
import os

import requests

OLLAMA_URL = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
if not OLLAMA_URL.startswith("http"):
    OLLAMA_URL = f"http://{OLLAMA_URL}"

# Context window requested from Ollama (tokens). Must hold prompt + answer.
NUM_CTX = 32_768
# Rough character budget for transcript text we send in one request (~4 chars/token).
MAX_INPUT_CHARS = 80_000
# Local generation can be slow; allow up to 15 minutes per request.
_TIMEOUT = 900


def list_models() -> list[str]:
    """Returns names of locally installed models, or [] if Ollama is not reachable."""
    try:
        resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        resp.raise_for_status()
        return [m["name"] for m in resp.json().get("models", [])]
    except requests.RequestException:
        return []


def chat(model: str, messages: list[dict]) -> str:
    """Sends chat messages ({"role": system|user|assistant, "content": str}) and returns the reply."""
    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": False,
                "options": {"num_ctx": NUM_CTX, "temperature": 0.3},
            },
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Ollama request failed ({exc}). Is Ollama running and is model '{model}' installed?"
        ) from exc
    content = resp.json().get("message", {}).get("content", "").strip()
    if not content:
        raise RuntimeError(f"Ollama model '{model}' returned an empty response.")
    return content
