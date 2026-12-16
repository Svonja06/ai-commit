"""In-memory stand-in for ``urllib.request.urlopen``."""

from __future__ import annotations

import json
from typing import Any

import pytest


class DummyResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> DummyResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def patch_chat(
    monkeypatch: pytest.MonkeyPatch,
    *,
    content: str = "feat: add widget\n\nAdd the widget.\n",
    exc: BaseException | None = None,
    capture: dict[str, Any] | None = None,
) -> None:
    """Replace urlopen. ``capture`` receives the URL, timeout, and JSON body."""

    def fake(request: Any, timeout: float | None = None) -> DummyResponse:
        if capture is not None:
            capture["url"] = request.full_url
            capture["timeout"] = timeout
            capture["body"] = json.loads(request.data.decode("utf-8"))
            capture["method"] = request.get_method()
        if exc is not None:
            raise exc
        payload = json.dumps(
            {"message": {"role": "assistant", "content": content}, "done": True}
        ).encode("utf-8")
        return DummyResponse(payload)

    monkeypatch.setattr("ai_commit.ollama.urlopen", fake)
