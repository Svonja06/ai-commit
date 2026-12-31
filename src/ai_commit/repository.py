"""Git repository helpers. All git calls go through subprocess, never a shell."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ai_commit.errors import AiCommitError


@dataclass(frozen=True)
class FileChange:
    """One path in the index, from ``git diff --staged --name-status -z``."""

    status: str
    path: str
    old_path: str | None = None


def ensure_repository(cwd: Path) -> Path:
    """Return the working-tree root that contains ``cwd``."""
    if not cwd.exists():
        raise AiCommitError(f"Directory does not exist: {cwd}")
    if not cwd.is_dir():
        raise AiCommitError(f"Not a directory: {cwd}")
    try:
        result = _run(["rev-parse", "--show-toplevel"], cwd)
    except AiCommitError as exc:
        if "not a git repository" in str(exc).lower():
            raise AiCommitError(f"Not a git repository: {cwd}") from exc
        raise
    root = result.strip()
    if not root:
        raise AiCommitError(f"Not a git repository: {cwd}")
    return Path(root)


def hooks_directory(cwd: Path) -> Path:
    """Return the hooks directory Git will use, honoring worktrees and core.hooksPath.

    ``git rev-parse --git-path hooks`` may return a path relative to ``cwd``.
    """
    ensure_repository(cwd)
    raw = _run(["rev-parse", "--git-path", "hooks"], cwd).strip()
    if not raw:
        raise AiCommitError(f"Not a git repository: {cwd}")
    path = Path(raw)
    if not path.is_absolute():
        path = cwd / path
    return path


def staged_changes(repo: Path) -> list[FileChange]:
    """Return staged file changes. Renames keep both paths."""
    raw = _run(["diff", "--staged", "-M", "--name-status", "-z"], repo)
    return parse_name_status_z(raw)


def numstat_map(repo: Path) -> dict[str, tuple[str, str]]:
    """Map the destination path to ``(added, deleted)``. Binary files use ``-``."""
    raw = _run(["diff", "--staged", "-M", "--numstat", "-z"], repo)
    return parse_numstat_z(raw)


def staged_text_diff(repo: Path, paths: list[str]) -> str:
    """Unified diff of ``paths`` only. An empty path list is an empty diff."""
    if not paths:
        return ""
    return _run(
        ["diff", "--staged", "-M", "--no-color", "--no-ext-diff", "--", *paths],
        repo,
    )


def commit_index(repo: Path, message: str) -> str:
    """Create a commit from the index using ``git commit -F -``. Return git's summary."""
    if not message.strip():
        raise AiCommitError("Refusing to commit an empty message.")
    try:
        result = subprocess.run(
            ["git", "commit", "-F", "-"],
            cwd=repo,
            input=message,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_env(),
            check=False,
        )
    except FileNotFoundError as exc:
        raise AiCommitError("git was not found on PATH.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise AiCommitError(detail or "git commit failed.")
    return (result.stdout or "").strip()


def parse_name_status_z(data: str) -> list[FileChange]:
    """Parse ``git diff --name-status -z`` output, including rename records."""
    parts = _z_parts(data)
    changes: list[FileChange] = []
    index = 0
    while index < len(parts):
        status = parts[index]
        index += 1
        if not status:
            continue
        code = status[0]
        if code in {"R", "C"}:
            if index + 1 >= len(parts):
                break
            old_path = parts[index]
            new_path = parts[index + 1]
            index += 2
            changes.append(FileChange(status=code, path=new_path, old_path=old_path))
            continue
        if index >= len(parts):
            break
        changes.append(FileChange(status=code, path=parts[index]))
        index += 1
    return changes


def parse_numstat_z(data: str) -> dict[str, tuple[str, str]]:
    """Parse ``git diff --numstat -z``.

    A rename is ``added\\tdeleted\\t\\0old\\0new\\0`` (an empty path, then the two names).
    Other rows are ``added\\tdeleted\\tpath\\0``.
    """
    parts = _z_parts(data)
    stats: dict[str, tuple[str, str]] = {}
    index = 0
    while index < len(parts):
        header = parts[index]
        index += 1
        bits = header.split("\t")
        if len(bits) != 3:
            continue
        added, deleted, path = bits
        if path == "":
            if index + 1 >= len(parts):
                break
            new_path = parts[index + 1]
            index += 2
            stats[new_path] = (added, deleted)
            continue
        stats[path] = (added, deleted)
    return stats


def _z_parts(data: str) -> list[str]:
    if not data:
        return []
    parts = data.split("\0")
    if parts and parts[-1] == "":
        parts.pop()
    return parts


def _run(args: list[str], cwd: Path) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            env=_git_env(),
            check=False,
        )
    except FileNotFoundError as exc:
        raise AiCommitError("git was not found on PATH.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        lowered = detail.lower()
        if "not a git repository" in lowered or not detail:
            raise AiCommitError(f"Not a git repository: {cwd}")
        raise AiCommitError(detail)
    return result.stdout


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env
