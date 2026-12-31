"""CLI paths: dry-run, commit, environment defaults, and friendly errors."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import urllib.error
from email.message import EmailMessage
from pathlib import Path

import pytest

from ai_commit.cli import main
from ai_commit.message import clean_message
from tests.fake_http import patch_chat
from tests.gitutil import git

RAW_MESSAGE = "```\nfeat(api): add health route\n\nExpose a simple health check.\n```"


def _stage_source(repo: Path, name: str = "app.py", text: str = "VALUE = 1\n") -> None:
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name)


def test_module_help(tmp_path: Path) -> None:
    env = os.environ.copy()
    root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(root / "src")
    result = subprocess.run(
        [sys.executable, "-m", "ai_commit", "--help"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )
    assert result.returncode == 0
    assert "--dry-run" in result.stdout
    assert "--commit" in result.stdout
    assert "--model" in result.stdout
    assert "--hint" in result.stdout
    assert "--no-body" in result.stdout
    assert "--type" in result.stdout
    assert "--scope" in result.stdout
    assert "hook" in result.stdout


def test_not_a_git_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--cwd", str(tmp_path), "--dry-run"])
    assert code == 1
    error = capsys.readouterr().err
    assert "Not a git repository" in error
    assert "ai-commit:" in error


def test_nothing_staged(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    code = main(["--cwd", str(repo)])
    assert code == 1
    assert "Nothing is staged" in capsys.readouterr().err


def test_dry_run_prints_prompt_and_does_not_call_the_model(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _stage_source(repo, text="SOURCE_SENTINEL_9f3a = 1\n")
    (repo / "package-lock.json").write_text('{"lock":"LOCK_SENTINEL_9f3a"}\n', encoding="utf-8")
    git(repo, "add", "package-lock.json")
    code = main(["--cwd", str(repo), "--dry-run", "--model", "demo:1b", "--host", "127.0.0.1:9"])
    assert code == 0
    out = capsys.readouterr().out
    assert "model: demo:1b" in out
    assert "host: http://127.0.0.1:9" in out
    assert "--- user ---" in out
    assert "SOURCE_SENTINEL_9f3a" in out
    assert "LOCK_SENTINEL_9f3a" not in out
    assert "lockfile added: package-lock.json" in out
    log = git(repo, "log", "--oneline", check=False)
    assert log.returncode != 0


def test_dry_run_notes_a_truncated_diff(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    body = "\n".join(f"line {index} {'z' * 50}" for index in range(300)) + "\n"
    _stage_source(repo, name="big.py", text="START\n" + body + "END_SENTINEL\n")
    code = main(["--cwd", str(repo), "--dry-run", "--max-chars", "350"])
    assert code == 0
    out = capsys.readouterr().out
    assert "textual diff was truncated" in out
    assert "limit 350" in out
    assert "END_SENTINEL" not in out


def test_commit_yes_cleans_the_message_and_commits(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    capture: dict[str, object] = {}
    patch_chat(monkeypatch, content=RAW_MESSAGE, capture=capture)

    def fail_input(*args: object, **kwargs: object) -> str:
        raise AssertionError("confirmation prompt should be skipped with --yes")

    monkeypatch.setattr("builtins.input", fail_input)
    code = main(["--cwd", str(repo), "--commit", "--yes", "--timeout", "9"])
    assert code == 0
    logged = git(repo, "log", "-1", "--format=%B").stdout
    expected = clean_message(RAW_MESSAGE)
    assert expected is not None
    assert logged.strip() == expected.strip()
    assert "```" not in logged
    assert "feat(api): add health route" in capsys.readouterr().out
    body = capture["body"]
    assert isinstance(body, dict)
    assert body["stream"] is False
    assert "app.py" in body["messages"][1]["content"]
    assert capture["timeout"] == 9


def test_commit_declined_leaves_the_index_unstaged_changes(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    patch_chat(monkeypatch, content="feat: add app\n\nTrack the app module.\n")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *args, **kwargs: "n")
    code = main(["--cwd", str(repo), "--commit"])
    assert code == 1
    assert "Commit cancelled" in capsys.readouterr().err
    assert git(repo, "rev-parse", "HEAD", check=False).returncode != 0
    assert git(repo, "diff", "--staged", "--quiet", check=False).returncode == 1


def test_commit_without_a_tty_requires_yes(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    patch_chat(monkeypatch, content="feat: add app\n\nTrack the app module.\n")
    code = main(["--cwd", str(repo), "--commit"])
    assert code == 1
    assert "--yes" in capsys.readouterr().err
    assert git(repo, "rev-parse", "HEAD", check=False).returncode != 0


def test_fallback_is_reported_on_stderr_and_can_be_committed(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo, name="widget.py")
    patch_chat(monkeypatch, content="Sorry, I cannot write that.")
    code = main(["--cwd", str(repo), "--commit", "--yes"])
    assert code == 0
    captured = capsys.readouterr()
    assert "not usable" in captured.err
    assert "fallback" in captured.err
    logged = git(repo, "log", "-1", "--format=%B").stdout
    assert logged.startswith("chore: update files\n")
    assert "widget.py" in logged


def test_long_subject_is_trimmed_without_a_fallback(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    patch_chat(monkeypatch, content="feat: " + "word " * 40)
    code = main(["--cwd", str(repo), "--yes"])
    assert code == 0
    captured = capsys.readouterr()
    assert "not usable" not in captured.err
    subject = captured.out.splitlines()[0]
    assert subject.startswith("feat: ")
    assert len(subject) <= 72


def test_model_not_found_is_a_friendly_error(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    error = urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=404,
        msg="Not Found",
        hdrs=EmailMessage(),
        fp=io.BytesIO(b'{"error":"model \'missing:latest\' not found"}'),
    )
    patch_chat(monkeypatch, exc=error)
    code = main(["--cwd", str(repo), "--model", "missing:latest"])
    assert code == 1
    error = capsys.readouterr().err
    assert "not found" in error
    assert "missing:latest" in error


def test_unreachable_and_timeout(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    patch_chat(monkeypatch, exc=urllib.error.URLError(ConnectionRefusedError("refused")))
    code = main(["--cwd", str(repo), "--host", "http://localhost:11434"])
    assert code == 1
    assert "Could not reach Ollama" in capsys.readouterr().err

    patch_chat(monkeypatch, exc=TimeoutError("slow"))
    code = main(["--cwd", str(repo), "--timeout", "4"])
    assert code == 1
    assert "timed out after 4s" in capsys.readouterr().err


def test_env_defaults_and_flag_overrides(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    monkeypatch.setenv("AI_COMMIT_MODEL", "env-model:1b")
    monkeypatch.setenv("OLLAMA_HOST", "10.0.0.2:11434")
    code = main(["--cwd", str(repo), "--dry-run"])
    assert code == 0
    out = capsys.readouterr().out
    assert "model: env-model:1b" in out
    assert "host: http://10.0.0.2:11434" in out

    code = main(
        [
            "--cwd",
            str(repo),
            "--dry-run",
            "--model",
            "flag-model:3b",
            "--host",
            "http://example.test",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "model: flag-model:3b" in out
    assert "host: http://example.test" in out


def test_invalid_max_chars_and_conflicting_flags(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--cwd", str(repo), "--max-chars", "0", "--dry-run"])
    assert code == 1
    assert "positive integer" in capsys.readouterr().err

    code = main(["--dry-run", "--commit"])
    assert code == 1
    assert "not both" in capsys.readouterr().err


def test_bad_env_max_chars(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("AI_COMMIT_MAX_CHARS", "lots")
    code = main(["--cwd", str(repo), "--dry-run"])
    assert code == 1
    assert "AI_COMMIT_MAX_CHARS" in capsys.readouterr().err


def test_argparse_rejects_a_non_integer_max_chars(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--max-chars", "abc"])
    assert code == 2
    assert "max-chars" in capsys.readouterr().err


def test_commit_reports_a_failing_hook(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho hook-failed >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    patch_chat(monkeypatch, content="feat: add app\n\nTrack the app module.\n")
    code = main(["--cwd", str(repo), "--commit", "--yes"])
    assert code == 1
    assert "hook-failed" in capsys.readouterr().err


@pytest.mark.parametrize("hint", ["", "   ", "\n\t "])
def test_blank_hint_is_rejected(hint: str, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--hint", hint, "--dry-run"])
    assert code == 1
    error = capsys.readouterr().err
    assert "ai-commit: --hint must not be empty or whitespace." in error


def test_invalid_type_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--type", "feature", "--dry-run"])
    assert code == 1
    error = capsys.readouterr().err
    assert "ai-commit:" in error
    assert "--type" in error
    assert "feature" in error
    assert "feat" in error

    code = main(["--type", "   ", "--dry-run"])
    assert code == 1
    assert "got '   '" in capsys.readouterr().err


@pytest.mark.parametrize(
    "scope",
    ["", "   ", "api)", "(cli)", "api(v2)", "a\nb", "a\rb"],
)
def test_invalid_scope_is_rejected(scope: str, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--scope", scope, "--dry-run"])
    assert code == 1
    error = capsys.readouterr().err
    assert "ai-commit:" in error
    assert "--scope" in error
    if scope.strip():
        assert "parentheses or newlines" in error
    else:
        assert "empty or whitespace" in error


def test_overlong_scope_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--scope", "s" * 80, "--dry-run"])
    assert code == 1
    error = capsys.readouterr().err
    assert "--scope" in error
    assert "72" in error


def test_dry_run_includes_hint_type_scope_and_no_body(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _stage_source(repo, text="SOURCE_SENTINEL_9f3a = 1\n")
    code = main(
        [
            "--cwd",
            str(repo),
            "--dry-run",
            "--hint", "  callers need a bounded wait  ",
            "--type",
            " ReFactor ",
            "--scope",
            "  cli  ",
            "--no-body",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    context = out.index("Context:\ncallers need a bounded wait")
    diff = out.index("\nDiff:\n")
    user = out.index("--- user ---")
    assert user < context < diff
    assert "SOURCE_SENTINEL_9f3a" in out
    assert "type must be refactor" in out
    assert "scope must be cli" in out
    assert "output only a single subject line; do not include a body" in out
    assert git(repo, "log", "--oneline", check=False).returncode != 0


def test_flags_shape_the_request_and_the_printed_message(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo)
    capture: dict[str, object] = {}
    patch_chat(
        monkeypatch,
        content="fix(api)!: add route\n\nExplain the route.\n",
        capture=capture,
    )
    code = main(
        [
            "--cwd",
            str(repo),
            "--hint",
            "callers need a stable health check",
            "--type",
            "Feat",
            "--scope",
            "cli",
            "--no-body",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert captured.out == "feat(cli)!: add route\n"
    assert "health check" not in captured.out
    assert "not usable" not in captured.err
    body = capture["body"]
    assert isinstance(body, dict)
    system = body["messages"][0]["content"]
    user = body["messages"][1]["content"]
    assert "type must be feat" in system
    assert "scope must be cli" in system
    assert "single subject line" in system
    assert "Context:\ncallers need a stable health check" in user
    assert user.index("Context:") < user.index("Diff:")


def test_type_and_scope_are_enforced_on_commit(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo, name="widget.py")
    patch_chat(monkeypatch, content="chore(other): add widget.\n\nTrack the widget module.\n")
    code = main(
        [
            "--cwd",
            str(repo),
            "--commit",
            "--yes",
            "--type",
            "fix",
            "--scope",
            "api v2",
        ]
    )
    assert code == 0
    logged = git(repo, "log", "-1", "--format=%B").stdout
    assert logged.strip() == "fix(api v2): add widget\n\nTrack the widget module."
    assert "fix(api v2): add widget" in capsys.readouterr().out


def test_fallback_respects_type_scope_and_no_body(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _stage_source(repo, name="widget.py")
    patch_chat(monkeypatch, content="Sorry, I cannot write that.")
    code = main(
        [
            "--cwd",
            str(repo),
            "--type",
            "fix",
            "--scope",
            "cli",
            "--no-body",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "not usable" in captured.err
    assert captured.out == "fix(cli): update files\n"
    assert "widget.py" not in captured.out

    patch_chat(monkeypatch, content="still not a commit message")
    code = main(["--cwd", str(repo), "--type", "docs", "--scope", "readme"])
    assert code == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("docs(readme): update files\n\n")
    assert "widget.py" in captured.out


def test_default_model_and_host_when_env_is_unset(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _stage_source(repo)
    code = main(["--cwd", str(repo), "--dry-run"])
    assert code == 0
    out = capsys.readouterr().out
    assert "model: qwen2.5-coder:7b" in out
    assert "host: http://localhost:11434" in out
