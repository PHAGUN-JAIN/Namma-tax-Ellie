"""Minimal Ollama chat client. No third-party dependencies.

Configure with environment variables:
  ELLIE_LLM     "ollama" (default) or "none" to force the template fallback
  ELLIE_MODEL   Ollama model name (default "mistral-nemo": better writing, ~4 min per run;
              "llama3.2" is ~3x faster with plainer text)
  OLLAMA_HOST base URL (default "http://localhost:11434")
"""
import json
import os
import time
import urllib.error
import urllib.request

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
MODEL = os.environ.get("ELLIE_MODEL", "mistral-nemo")
PROVIDER = os.environ.get("ELLIE_LLM", "ollama")


class LLMUnavailable(Exception):
    pass


def _post(path: str, body: dict, timeout: int = 180) -> dict:
    req = urllib.request.Request(
        HOST + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def available() -> tuple[bool, str]:
    """Return (ok, reason). ok is False when the template fallback should be used."""
    if PROVIDER == "none":
        return False, "ELLIE_LLM=none"
    try:
        with urllib.request.urlopen(HOST + "/api/tags", timeout=3) as r:
            names = [m["name"] for m in json.loads(r.read()).get("models", [])]
    except (urllib.error.URLError, OSError) as e:
        return False, f"Ollama not reachable at {HOST}: {e}"
    if not any(n == MODEL or n.split(":")[0] == MODEL for n in names):
        return False, f"model {MODEL!r} not installed (have: {', '.join(names)})"
    return True, f"ollama:{MODEL}"


def chat(messages: list[dict], tools: list[dict] | None = None, schema: dict | None = None,
         max_tokens: int = 700, timeout: int = 90) -> dict:
    """One chat turn. Returns {"message": {...}, "seconds": float}.

    schema: a JSON schema; Ollama constrains the reply to match it (structured outputs).
    max_tokens caps generation so a model can't run on indefinitely.
    """
    body = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": max_tokens},
    }
    if tools:
        body["tools"] = tools
    if schema:
        body["format"] = schema
    t0 = time.time()
    try:
        resp = _post("/api/chat", body, timeout=timeout)
    except (urllib.error.URLError, OSError) as e:
        raise LLMUnavailable(str(e)) from e
    return {"message": _recover_text_tool_calls(resp.get("message", {})), "seconds": round(time.time() - t0, 2)}


def _recover_text_tool_calls(msg: dict) -> dict:
    """Some models (e.g. mistral-nemo) sometimes emit tool calls as text: '[TOOL_CALLS][{...}]'.
    Convert those into structured tool_calls so the agent loop treats them the same way."""
    content = msg.get("content") or ""
    if msg.get("tool_calls") or "[TOOL_CALLS]" not in content:
        return msg
    raw = content.split("[TOOL_CALLS]", 1)[1].strip()
    try:
        calls = json.loads(raw[: raw.rindex("]") + 1])
    except ValueError:
        return msg
    if isinstance(calls, dict):
        calls = [calls]
    parsed = [{"function": {"name": c["name"], "arguments": c.get("arguments") or {}}}
              for c in calls if isinstance(c, dict) and isinstance(c.get("name"), str)]
    if not parsed:
        return msg
    return {**msg, "content": "", "tool_calls": parsed, "recovered_from_text": True}


def chat_json(messages: list[dict], schema: dict) -> tuple[dict | None, dict]:
    """Chat turn constrained to a JSON schema. Returns (parsed_or_None, raw_result)."""
    res = chat(messages, schema=schema)
    try:
        parsed = json.loads(res["message"].get("content") or "")
        return (parsed if isinstance(parsed, dict) else None), res
    except json.JSONDecodeError:
        return None, res
