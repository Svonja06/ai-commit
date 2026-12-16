"""HTTP client for a local Ollama server.

Uses ``POST /api/chat`` with ``stream`` off. The staged diff is sent only to
the configured host.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.request import Request, urlopen

from ai_commit.errors import AiCommitError

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_MODEL = "qwen2.5-coder:7b"
DEFAULT_TIMEOUT = 120.0


def normalize_host(host: str) -> str:
    """Return a base URL. A bare ``host:port`` receives an ``http://`` prefix."""
    value = host.strip().rstrip("/")
    if not value:
        raise AiCommitError("Ollama host is empty. Set --host or OLLAMA_HOST.")
    if "://" not in value:
        value = "http://" + value
    return value


def chat(*, host: str, model: str, system: str, user: str, timeout: float) -> str:
    """Send one non-streaming chat request and return the assistant text."""
    base = normalize_host(host)
    if not model.strip():
        raise AiCommitError("Model name is empty. Set --model or AI_COMMIT_MODEL.")
    url = base + "/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0.2},
    }
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = _error_detail(exc.read())
        if _is_missing_model(exc.code, detail):
            raise _missing_model(model, base) from exc
        extra = f": {detail}" if detail else ""
        raise AiCommitError(f"Ollama returned HTTP {exc.code} from {base}{extra}.") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise _timed_out(base, timeout) from exc
        raise _unreachable(base, exc.reason) from exc
    except TimeoutError as exc:
        raise _timed_out(base, timeout) from exc
    except OSError as exc:
        raise _unreachable(base, exc) from exc

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise AiCommitError("Ollama returned a response that was not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise AiCommitError("Ollama returned a response that was not a JSON object.")
    error = parsed.get("error")
    if isinstance(error, str) and error.strip():
        if _is_missing_model(404, error):
            raise _missing_model(model, base)
        raise AiCommitError(f"Ollama error: {error}")
    content = _message_content(parsed)
    if not isinstance(content, str):
        return ""
    return content


def _message_content(parsed: dict[str, object]) -> object:
    message = parsed.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str) and content:
            return content
    response = parsed.get("response")
    if isinstance(response, str):
        return response
    if isinstance(message, dict):
        return message.get("content") or ""
    return ""


def _error_detail(body: bytes) -> str:
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return text[:300]
    if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
        return parsed["error"][:300]
    return text[:300]


def _is_missing_model(status: int, detail: str) -> bool:
    text = detail.lower()
    if "not found" in text and "model" in text:
        return True
    return status == 404 and "model" in text


def _missing_model(model: str, host: str) -> AiCommitError:
    return AiCommitError(
        f"Model {model!r} was not found at {host}. "
        f"Pull it with `ollama pull {model}` or pass --model."
    )


def _timed_out(host: str, timeout: float) -> AiCommitError:
    return AiCommitError(f"Ollama timed out after {_format_seconds(timeout)}s at {host}.")


def _unreachable(host: str, reason: object) -> AiCommitError:
    detail = f" ({reason})" if reason else ""
    return AiCommitError(f"Could not reach Ollama at {host}. Is it running?{detail}")


def _format_seconds(timeout: float) -> str:
    if float(timeout).is_integer():
        return str(int(timeout))
    return str(timeout)
