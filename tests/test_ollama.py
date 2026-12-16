"""Ollama HTTP client with mocked responses. No socket is opened."""

from __future__ import annotations

import io
import json
import urllib.error
from email.message import EmailMessage

import pytest

from ai_commit.errors import AiCommitError
from ai_commit.ollama import chat, normalize_host
from tests.fake_http import DummyResponse, patch_chat


def test_normalize_host_adds_a_scheme_and_strips_a_slash() -> None:
    assert normalize_host("localhost:11434") == "http://localhost:11434"
    assert normalize_host("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    with pytest.raises(AiCommitError, match="empty"):
        normalize_host("   ")


def test_chat_success(monkeypatch: pytest.MonkeyPatch) -> None:
    capture: dict[str, object] = {}
    patch_chat(monkeypatch, content="feat: add widget\n", capture=capture)
    text = chat(
        host="127.0.0.1:11434",
        model="qwen2.5-coder:7b",
        system="system-text",
        user="user-text",
        timeout=3,
    )
    assert text == "feat: add widget\n"
    assert capture["url"] == "http://127.0.0.1:11434/api/chat"
    assert capture["timeout"] == 3
    assert capture["method"] == "POST"
    body = capture["body"]
    assert isinstance(body, dict)
    assert body["stream"] is False
    assert body["model"] == "qwen2.5-coder:7b"
    assert body["messages"][0] == {"role": "system", "content": "system-text"}
    assert body["messages"][1] == {"role": "user", "content": "user-text"}


def test_chat_reads_generate_style_response_field(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(request: object, timeout: float | None = None) -> DummyResponse:
        return DummyResponse(json.dumps({"response": "fix: from generate"}).encode())

    monkeypatch.setattr("ai_commit.ollama.urlopen", fake)
    assert chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=1) == (
        "fix: from generate"
    )


def test_connection_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_chat(
        monkeypatch,
        exc=urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
    )
    with pytest.raises(AiCommitError, match="Could not reach Ollama") as caught:
        chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=5)
    assert "Is it running?" in str(caught.value)


def test_timeout_direct_and_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_chat(monkeypatch, exc=TimeoutError("timed out"))
    with pytest.raises(AiCommitError, match="timed out after 5s"):
        chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=5)

    patch_chat(monkeypatch, exc=urllib.error.URLError(TimeoutError("timed out")))
    with pytest.raises(AiCommitError, match="timed out after 2s"):
        chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=2)


def test_model_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    error = urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=404,
        msg="Not Found",
        hdrs=EmailMessage(),
        fp=io.BytesIO(b'{"error":"model \'missing:latest\' not found"}'),
    )
    patch_chat(monkeypatch, exc=error)
    with pytest.raises(AiCommitError, match="not found") as caught:
        chat(host="http://localhost:11434", model="missing:latest", system="s", user="u", timeout=1)
    assert "missing:latest" in str(caught.value)
    assert "ollama pull" in str(caught.value)


def test_other_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    error = urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=500,
        msg="Server Error",
        hdrs=EmailMessage(),
        fp=io.BytesIO(b'{"error":"something broke"}'),
    )
    patch_chat(monkeypatch, exc=error)
    with pytest.raises(AiCommitError, match="HTTP 500"):
        chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=1)


def test_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "ai_commit.ollama.urlopen",
        lambda request, timeout=None: DummyResponse(b"not-json"),
    )
    with pytest.raises(AiCommitError, match="not valid JSON"):
        chat(host="http://localhost:11434", model="m", system="s", user="u", timeout=1)


def test_json_error_field_for_missing_model(monkeypatch: pytest.MonkeyPatch) -> None:
    body = json.dumps({"error": "model 'gone:1b' not found"}).encode()
    monkeypatch.setattr(
        "ai_commit.ollama.urlopen",
        lambda request, timeout=None: DummyResponse(body),
    )
    with pytest.raises(AiCommitError, match="gone:1b"):
        chat(host="http://localhost:11434", model="gone:1b", system="s", user="u", timeout=1)
