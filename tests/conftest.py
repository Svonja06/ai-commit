"""Shared fixtures. Tests never touch the network or a real Ollama server."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.gitutil import init_repo


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access is disabled in tests")

    monkeypatch.setattr("ai_commit.ollama.urlopen", blocked)


@pytest.fixture(autouse=True)
def _clear_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "AI_COMMIT_MODEL",
        "OLLAMA_HOST",
        "AI_COMMIT_MAX_CHARS",
        "AI_COMMIT_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "repo")
