"""Temporary git repositories for tests."""

from __future__ import annotations

import subprocess
from pathlib import Path


def init_repo(path: Path) -> Path:
    """Create a repository with its own identity and an empty hooks directory.

    The hooks path is local so a developer machine's global hooks do not run.
    """
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)
    git(path, "config", "user.name", "Test User")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "commit.gpgsign", "false")
    hooks = path / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    git(path, "config", "core.hooksPath", str(hooks))
    return path


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=check,
        capture_output=True,
        text=True,
    )
