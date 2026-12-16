"""Staged diff preparation: lockfiles, binaries, and truncation."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_commit.errors import AiCommitError
from ai_commit.staged import is_lockfile, prepare_diff, truncate_diff
from tests.gitutil import git


def test_truncate_diff_caps_length_on_a_newline() -> None:
    text = ("x" * 30 + "\n") * 20
    kept, omitted = truncate_diff(text, 100)
    assert len(kept) <= 100
    assert kept.endswith("\n")
    assert len(kept) + omitted == len(text)
    same, nothing = truncate_diff("short\n", 100)
    assert same == "short\n"
    assert nothing == 0


def test_truncate_diff_rejects_a_non_positive_budget() -> None:
    with pytest.raises(AiCommitError, match="positive integer"):
        truncate_diff("abc", 0)


def test_lockfile_names() -> None:
    assert is_lockfile("apps/web/package-lock.json")
    assert is_lockfile("go.sum")
    assert is_lockfile("Cargo.lock")
    assert is_lockfile("src/app.py") is False


def test_lockfile_and_binary_are_summarized(repo: Path) -> None:
    source = "SOURCE_SENTINEL_9f3a = 1\n"
    lock = '{"lock": "LOCK_SENTINEL_9f3a"}\n' * 50
    (repo / "app.py").write_text(source, encoding="utf-8")
    (repo / "package-lock.json").write_text(lock, encoding="utf-8")
    (repo / "logo.bin").write_bytes(b"\0BINARY_SENTINEL_9f3a")
    git(repo, "add", "app.py", "package-lock.json", "logo.bin")

    prepared = prepare_diff(repo, max_chars=12_000)
    joined = "\n".join(prepared.headlines)
    assert "modified: app.py" in joined or "added: app.py" in joined
    assert "lockfile added: package-lock.json (+" in joined
    assert "binary added: logo.bin" in joined
    assert "SOURCE_SENTINEL_9f3a" in prepared.diff_text
    assert "LOCK_SENTINEL_9f3a" not in prepared.diff_text
    assert "BINARY_SENTINEL_9f3a" not in prepared.diff_text
    assert "Binary files" not in prepared.diff_text
    assert prepared.omitted_chars == 0


def test_large_text_diff_is_truncated_with_a_budget(repo: Path) -> None:
    body = "START_SENTINEL\n" + ("\n".join(f"line {i} {'y' * 40}" for i in range(400)))
    body += "\nEND_SENTINEL\n"
    (repo / "big.py").write_text(body, encoding="utf-8")
    git(repo, "add", "big.py")

    prepared = prepare_diff(repo, max_chars=400)
    assert prepared.truncated
    assert len(prepared.diff_text) <= 400
    assert prepared.omitted_chars > 0
    assert "START_SENTINEL" in prepared.diff_text
    assert "END_SENTINEL" not in prepared.diff_text


def test_nothing_staged(repo: Path) -> None:
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(AiCommitError, match="Nothing is staged"):
        prepare_diff(repo, max_chars=1000)


def test_deleted_text_file_is_included(repo: Path) -> None:
    (repo / "old.py").write_text("REMOVE_ME = True\n", encoding="utf-8")
    git(repo, "add", "old.py")
    git(repo, "commit", "-m", "add old")
    git(repo, "rm", "old.py")
    prepared = prepare_diff(repo, max_chars=4000)
    assert any(line.startswith("deleted: old.py") for line in prepared.headlines)
    assert "REMOVE_ME" in prepared.diff_text


def test_renamed_text_file_is_diffed(repo: Path) -> None:
    original = "".join(f"line {index}\n" for index in range(30))
    (repo / "old.py").write_text(original, encoding="utf-8")
    git(repo, "add", "old.py")
    git(repo, "commit", "-m", "add old")
    git(repo, "mv", "old.py", "new.py")
    updated = original.replace("line 0\n", "line changed\n", 1)
    (repo / "new.py").write_text(updated, encoding="utf-8")
    git(repo, "add", "new.py")
    prepared = prepare_diff(repo, max_chars=8000)
    assert any("old.py -> new.py" in line for line in prepared.headlines)
    assert "line changed" in prepared.diff_text
