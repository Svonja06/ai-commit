"""Parsers for git's NUL-separated diff records, plus repository detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_commit.errors import AiCommitError
from ai_commit.repository import ensure_repository, parse_name_status_z, parse_numstat_z
from tests.gitutil import git, init_repo


def test_parse_name_status_includes_renames() -> None:
    data = "A\0image.bin\0R100\0src.py\0renamed.py\0M\0keep.py\0"
    changes = parse_name_status_z(data)
    assert [(item.status, item.old_path, item.path) for item in changes] == [
        ("A", None, "image.bin"),
        ("R", "src.py", "renamed.py"),
        ("M", None, "keep.py"),
    ]


def test_parse_numstat_rename_and_binary() -> None:
    data = "-\t-\timage.bin\x000\t0\t\0src.py\0renamed.py\x001\t2\tkeep.py\0"
    stats = parse_numstat_z(data)
    assert stats == {
        "image.bin": ("-", "-"),
        "renamed.py": ("0", "0"),
        "keep.py": ("1", "2"),
    }


def test_ensure_repository_finds_root_from_a_subdirectory(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    nested = repo / "pkg"
    nested.mkdir()
    assert ensure_repository(nested).resolve() == repo.resolve()


def test_ensure_repository_rejects_a_plain_directory(tmp_path: Path) -> None:
    with pytest.raises(AiCommitError, match="Not a git repository"):
        ensure_repository(tmp_path)


def test_real_git_rename_numstat_round_trip(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    (repo / "src.py").write_text("print('hi')\n", encoding="utf-8")
    git(repo, "add", "src.py")
    git(repo, "commit", "-m", "init")
    git(repo, "mv", "src.py", "renamed.py")
    name_status = git(repo, "diff", "--staged", "--name-status", "-z").stdout
    numstat = git(repo, "diff", "--staged", "--numstat", "-z").stdout
    changes = parse_name_status_z(name_status)
    stats = parse_numstat_z(numstat)
    assert changes[0].path == "renamed.py"
    assert changes[0].old_path == "src.py"
    assert "renamed.py" in stats
