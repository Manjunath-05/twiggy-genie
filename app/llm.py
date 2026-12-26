"""A very small client for any OpenAI-compatible chat API."""
import anyio
import httpx

from . import config
from .errors import AppError


async def complete(messages: list[dict], tools: list[dict]) -> tuple[dict, dict]:
    """Returns (assistant message, token usage). Waits and retries when rate limited."""
    if not config.LLM_API_KEY:
        raise AppError("No LLM key is configured. Set GEMINI_API_KEY or GROQ_API_KEY.", status=503)
    async with httpx.AsyncClient(timeout=60) as http:
        for wait in (2, 8, 20, None):
            r = await http.post(f"{config.LLM_BASE_URL}/chat/completions",
                                headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
                                json={"model": config.LLM_MODEL, "messages": messages, "tools": tools})
            if r.status_code not in (429, 500, 502, 503) or wait is None:
                break
            await anyio.sleep(wait)
    if r.status_code != 200:
        raise AppError(f"The language model returned HTTP {r.status_code}: {r.text[:200]}", status=502)
    body = r.json()
    return body["choices"][0]["message"], body.get("usage") or {}
