"""Turn the staged index into a prompt-sized diff.

Lockfiles and binary files are summarized. Textual diffs are truncated to a
character budget, and the caller puts a note about that in the prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ai_commit.errors import AiCommitError
from ai_commit.repository import FileChange, numstat_map, staged_changes, staged_text_diff

DEFAULT_MAX_CHARS = 12_000

# Names that do not already end in ``.lock``. Comparison is case-insensitive.
LOCKFILE_NAMES = frozenset(
    {
        "package-lock.json",
        "npm-shrinkwrap.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "pnpm-lock.yml",
        "bun.lock",
        "bun.lockb",
        "poetry.lock",
        "pipfile.lock",
        "uv.lock",
        "cargo.lock",
        "gemfile.lock",
        "composer.lock",
        "go.sum",
        "packages.lock.json",
        "mix.lock",
        "pubspec.lock",
        "flake.lock",
        "deno.lock",
        "pdm.lock",
        "package.resolved",
        "podfile.lock",
        "cartfile.resolved",
    }
)

_VERBS = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "T": "type-changed",
}


@dataclass(frozen=True)
class PreparedDiff:
    """What the model is allowed to see from the index."""

    headlines: tuple[str, ...]
    diff_text: str
    max_chars: int
    omitted_chars: int
    paths: tuple[str, ...]

    @property
    def truncated(self) -> bool:
        return self.omitted_chars > 0


def prepare_diff(repo: Path, max_chars: int) -> PreparedDiff:
    """Collect staged changes, summarize lockfiles and binaries, and truncate text."""
    if max_chars < 1:
        raise AiCommitError("--max-chars must be a positive integer.")
    changes = staged_changes(repo)
    if not changes:
        raise AiCommitError(
            "Nothing is staged. Stage files with git add, then run ai-commit again."
        )
    stats = numstat_map(repo)
    headlines: list[str] = []
    text_paths: list[str] = []
    for change in changes:
        added, deleted = stats.get(change.path, ("?", "?"))
        if _is_lock_change(change):
            headlines.append(_headline(change, "lockfile", added, deleted))
            continue
        if added == "-" or deleted == "-":
            headlines.append(_headline(change, "binary", added, deleted))
            continue
        headlines.append(_headline(change, "", added, deleted))
        text_paths.append(change.path)
    diff_text = display_text(staged_text_diff(repo, text_paths))
    kept, omitted = truncate_diff(diff_text, max_chars)
    paths = tuple(display_text(change.path) for change in changes)
    safe_headlines = tuple(display_text(line) for line in headlines)
    return PreparedDiff(
        headlines=safe_headlines,
        diff_text=kept,
        max_chars=max_chars,
        omitted_chars=omitted,
        paths=paths,
    )


def truncate_diff(text: str, max_chars: int) -> tuple[str, int]:
    """Return ``(kept, omitted)``. ``kept`` is at most ``max_chars`` characters.

    When the cut lands near a newline, the kept text ends on that line so the
    model does not see a half-written hunk header.
    """
    if max_chars < 1:
        raise AiCommitError("--max-chars must be a positive integer.")
    if len(text) <= max_chars:
        return text, 0
    window = text[:max_chars]
    cut = window.rfind("\n")
    if cut >= max_chars // 2:
        kept = window[: cut + 1]
    else:
        kept = window
    return kept, len(text) - len(kept)


def is_lockfile(path: str) -> bool:
    """True for dependency lockfiles that should not be pasted into the prompt."""
    name = PurePosixPath(path).name.lower()
    if name in LOCKFILE_NAMES:
        return True
    return name.endswith((".lock", ".lock.json", ".lock.yaml", ".lock.yml"))


def display_text(text: str) -> str:
    """Make git's possibly non-UTF-8 paths safe to print and to send as JSON."""
    return text.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")


def _is_lock_change(change: FileChange) -> bool:
    if is_lockfile(change.path):
        return True
    return bool(change.old_path and is_lockfile(change.old_path))


def _headline(change: FileChange, kind: str, added: str, deleted: str) -> str:
    verb = _VERBS.get(change.status, "changed")
    if change.old_path and change.status in {"R", "C"}:
        where = f"{change.old_path} -> {change.path}"
    else:
        where = change.path
    label = f"{kind} {verb}".strip()
    counts = _counts(added, deleted) if kind == "lockfile" else ""
    return f"{label}: {where}{counts}"


def _counts(added: str, deleted: str) -> str:
    if added.isdigit() and deleted.isdigit():
        return f" (+{added}/-{deleted})"
    return ""
