"""Install, remove, and inspect the prepare-commit-msg hook."""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

from ai_commit.errors import AiCommitError
from ai_commit.repository import hooks_directory

HOOK_NAME = "prepare-commit-msg"
BACKUP_NAME = "prepare-commit-msg.bak"
HOOK_MARKER = "ai-commit-prepare-commit-msg"

# POSIX sh. Git for Windows runs hooks with its bundled shell.
HOOK_SCRIPT = f"""\
#!/bin/sh
# {HOOK_MARKER}
# Installed by ai-commit. Remove with: ai-commit hook uninstall
# Skip merge, squash, amend, and messages supplied with -m or -F.
if [ -n "$2" ]; then
  exit 0
fi
msg_file=$1
if [ -z "$msg_file" ]; then
  exit 0
fi
tmp="$msg_file.ai-commit.$$"
if ai-commit >"$tmp"; then
  if [ -s "$tmp" ]; then
    cat "$tmp" >"$msg_file" || true
  fi
fi
rm -f "$tmp"
exit 0
"""

STATUS_INSTALLED = "installed"
STATUS_NOT_INSTALLED = "not_installed"
STATUS_OTHER = "other_hook"

_STATUS_TEXT = {
    STATUS_INSTALLED: "installed",
    STATUS_NOT_INSTALLED: "not installed",
    STATUS_OTHER: "other hook present",
}


def hook_path(cwd: Path) -> Path:
    """Path of ``prepare-commit-msg`` in the directory Git uses for hooks."""
    return hooks_directory(cwd) / HOOK_NAME


def install_hook(cwd: Path, *, force: bool = False) -> Path:
    """Write the managed hook. Refuse a foreign hook unless ``force`` is set."""
    directory = hooks_directory(cwd)
    path = directory / HOOK_NAME
    backup = directory / BACKUP_NAME
    directory.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_file():
        raise AiCommitError(f"{path} exists and is not a file.")
    if path.is_file() and not _is_managed(path):
        if not force:
            raise AiCommitError(
                "A prepare-commit-msg hook is already present. "
                "Pass --force to replace it after saving a backup."
            )
        shutil.copy2(path, backup)
    path.write_text(HOOK_SCRIPT, encoding="utf-8", newline="\n")
    _make_executable(path)
    return path


def uninstall_hook(cwd: Path) -> str:
    """Remove the managed hook and restore ``prepare-commit-msg.bak`` when present.

    Return a short status: ``removed``, ``restored``, or ``not_installed``.
    """
    directory = hooks_directory(cwd)
    path = directory / HOOK_NAME
    backup = directory / BACKUP_NAME
    if not path.exists():
        return "not_installed"
    if not path.is_file() or not _is_managed(path):
        raise AiCommitError(
            "The prepare-commit-msg hook was not installed by ai-commit. Leaving it in place."
        )
    path.unlink()
    if backup.is_file():
        backup.replace(path)
        return "restored"
    return "removed"


def hook_status(cwd: Path) -> tuple[str, Path]:
    """Return ``(status, hook_path)`` for the repository at ``cwd``."""
    path = hook_path(cwd)
    if not path.exists():
        return STATUS_NOT_INSTALLED, path
    if path.is_file() and _is_managed(path):
        return STATUS_INSTALLED, path
    return STATUS_OTHER, path


def format_status(status: str, path: Path, *, as_json: bool) -> str:
    """Human-readable status, or a JSON object when ``as_json`` is set."""
    if as_json:
        payload = {"status": status, "path": str(path)}
        return json.dumps(payload, indent=None) + "\n"
    return _STATUS_TEXT[status] + "\n"


def _is_managed(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return HOOK_MARKER in text


def _make_executable(path: Path) -> None:
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if os.name != "nt":
        # Keep the file readable and executable even if the umask was restrictive.
        path.chmod(0o755)
