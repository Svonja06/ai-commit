"""Install, uninstall, and status for the prepare-commit-msg hook."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ai_commit.cli import main
from ai_commit.hook import BACKUP_NAME, HOOK_MARKER, HOOK_NAME, HOOK_SCRIPT
from tests.gitutil import git, init_repo

FOREIGN_HOOK = "#!/bin/sh\n# other-tool hook\nexit 0\n"


def _hook_file(repo: Path) -> Path:
    return repo / ".git" / "hooks" / HOOK_NAME


def _backup_file(repo: Path) -> Path:
    return repo / ".git" / "hooks" / BACKUP_NAME


def _run_hook(
    hook: Path,
    message_file: Path,
    *,
    source: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    args = [str(hook), str(message_file)]
    if source is not None:
        args.append(source)
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_install_writes_an_executable_managed_hook(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["hook", "install", "--cwd", str(repo)])
    assert code == 0
    path = _hook_file(repo)
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert HOOK_MARKER in text
    assert text == HOOK_SCRIPT
    assert 'if [ -n "$2" ]; then' in text
    assert "ai-commit" in text
    assert "exit 0" in text
    assert "Installed prepare-commit-msg hook" in capsys.readouterr().out


def test_repeat_install_changes_nothing(repo: Path) -> None:
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    path = _hook_file(repo)
    before = path.read_bytes()
    mode = path.stat().st_mode
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    assert path.read_bytes() == before
    assert path.stat().st_mode == mode
    assert not _backup_file(repo).exists()


def test_install_refuses_another_tools_hook(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _hook_file(repo)
    path.write_text(FOREIGN_HOOK, encoding="utf-8")
    path.chmod(0o755)
    code = main(["hook", "install", "--cwd", str(repo)])
    assert code == 1
    error = capsys.readouterr().err
    assert "ai-commit:" in error
    assert "--force" in error
    assert path.read_text(encoding="utf-8") == FOREIGN_HOOK
    assert not _backup_file(repo).exists()


def test_force_backs_up_a_foreign_hook(repo: Path) -> None:
    path = _hook_file(repo)
    path.write_text(FOREIGN_HOOK, encoding="utf-8")
    path.chmod(0o755)
    assert main(["hook", "install", "--force", "--cwd", str(repo)]) == 0
    assert HOOK_MARKER in path.read_text(encoding="utf-8")
    backup = _backup_file(repo)
    assert backup.is_file()
    assert backup.read_text(encoding="utf-8") == FOREIGN_HOOK


def test_uninstall_restores_the_backup(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _hook_file(repo)
    path.write_text(FOREIGN_HOOK, encoding="utf-8")
    path.chmod(0o755)
    assert main(["hook", "install", "--force", "--cwd", str(repo)]) == 0
    capsys.readouterr()
    assert main(["hook", "uninstall", "--cwd", str(repo)]) == 0
    assert "restored" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == FOREIGN_HOOK
    assert not _backup_file(repo).exists()


def test_uninstall_leaves_a_foreign_hook_alone(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _hook_file(repo)
    path.write_text(FOREIGN_HOOK, encoding="utf-8")
    code = main(["hook", "uninstall", "--cwd", str(repo)])
    assert code == 1
    assert "not installed by ai-commit" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == FOREIGN_HOOK


def test_status_reports_each_state(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["hook", "status", "--cwd", str(repo)]) == 0
    assert capsys.readouterr().out == "not installed\n"

    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    capsys.readouterr()
    assert main(["hook", "status", "--cwd", str(repo)]) == 0
    assert capsys.readouterr().out == "installed\n"

    assert main(["hook", "uninstall", "--cwd", str(repo)]) == 0
    capsys.readouterr()
    path = _hook_file(repo)
    path.write_text(FOREIGN_HOOK, encoding="utf-8")
    assert main(["hook", "status", "--cwd", str(repo)]) == 0
    assert capsys.readouterr().out == "other hook present\n"


def test_status_json(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["hook", "status", "--json", "--cwd", str(repo)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "not_installed"
    assert payload["path"].endswith(HOOK_NAME)

    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    capsys.readouterr()
    assert main(["hook", "status", "--json", "--cwd", str(repo)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "installed"

    assert main(["hook", "uninstall", "--cwd", str(repo)]) == 0
    _hook_file(repo).write_text(FOREIGN_HOOK, encoding="utf-8")
    capsys.readouterr()
    assert main(["hook", "status", "--json", "--cwd", str(repo)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "other_hook"


def test_install_honors_core_hooks_path(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    custom = tmp_path / "custom-hooks"
    custom.mkdir()
    git(repo, "config", "core.hooksPath", str(custom))
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    installed = custom / HOOK_NAME
    assert installed.is_file()
    assert HOOK_MARKER in installed.read_text(encoding="utf-8")
    assert not _hook_file(repo).exists()
    assert main(["hook", "status", "--cwd", str(repo)]) == 0


@pytest.mark.skipif(os.name == "nt", reason="executable bit is a Unix permission")
def test_installed_hook_is_executable(repo: Path) -> None:
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    mode = _hook_file(repo).stat().st_mode
    assert mode & stat.S_IXUSR
    assert os.access(_hook_file(repo), os.X_OK)


def test_hook_exits_zero_when_ai_commit_fails(repo: Path, tmp_path: Path) -> None:
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    message = tmp_path / "COMMIT_EDITMSG"
    original = "keep this message\n"
    message.write_text(original, encoding="utf-8")
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "ai-commit"
    stub.write_text("#!/bin/sh\necho failed >&2\nexit 1\n", encoding="utf-8")
    stub.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(stub_dir) + os.pathsep + env.get("PATH", "")
    result = _run_hook(_hook_file(repo), message, env=env)
    assert result.returncode == 0
    assert message.read_text(encoding="utf-8") == original


def test_hook_skips_sourced_messages(repo: Path, tmp_path: Path) -> None:
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    message = tmp_path / "COMMIT_EDITMSG"
    original = "typed by the caller\n"
    message.write_text(original, encoding="utf-8")
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "ai-commit"
    stub.write_text("#!/bin/sh\necho 'feat: generated'\n", encoding="utf-8")
    stub.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(stub_dir) + os.pathsep + env.get("PATH", "")
    for source in ("message", "merge", "squash", "commit"):
        message.write_text(original, encoding="utf-8")
        result = _run_hook(_hook_file(repo), message, source=source, env=env)
        assert result.returncode == 0
        assert message.read_text(encoding="utf-8") == original


def test_hook_writes_the_generated_message(repo: Path, tmp_path: Path) -> None:
    assert main(["hook", "install", "--cwd", str(repo)]) == 0
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text("\n# Please enter the commit message\n", encoding="utf-8")
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "ai-commit"
    stub.write_text("#!/bin/sh\necho 'feat: add hook commands'\n", encoding="utf-8")
    stub.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(stub_dir) + os.pathsep + env.get("PATH", "")
    result = _run_hook(_hook_file(repo), message, env=env)
    assert result.returncode == 0
    assert message.read_text(encoding="utf-8") == "feat: add hook commands\n"


@pytest.mark.parametrize("command", ["install", "uninstall", "status"])
def test_hook_commands_outside_a_git_repo(
    command: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["hook", command, "--cwd", str(tmp_path)])
    assert code == 1
    error = capsys.readouterr().err
    assert "ai-commit:" in error
    assert "Not a git repository" in error


def test_hook_help_lists_subcommands(tmp_path: Path) -> None:
    env = os.environ.copy()
    root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(root / "src")
    result = subprocess.run(
        [sys.executable, "-m", "ai_commit", "hook", "--help"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )
    assert result.returncode == 0
    assert "install" in result.stdout
    assert "uninstall" in result.stdout
    assert "status" in result.stdout
