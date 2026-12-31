"""Command-line entry point for ai-commit."""

from __future__ import annotations

import argparse
import math
import os
import sys
from pathlib import Path

from ai_commit.errors import AiCommitError
from ai_commit.hook import format_status, hook_status, install_hook, uninstall_hook
from ai_commit.message import COMMIT_TYPES, MAX_SUBJECT_LEN, clean_message, fallback_message
from ai_commit.ollama import DEFAULT_HOST, DEFAULT_MODEL, DEFAULT_TIMEOUT, chat, normalize_host
from ai_commit.prompt import build_system_prompt, build_user_prompt, format_dry_run
from ai_commit.repository import commit_index, ensure_repository
from ai_commit.staged import DEFAULT_MAX_CHARS, prepare_diff


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-commit",
        description=(
            "Draft a Conventional Commits message from the staged diff using a local Ollama model."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the prompt and diff summary that would be sent. Do not call Ollama.",
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Commit the index with the message after a y/N confirmation.",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the confirmation prompt used by --commit.",
    )
    parser.add_argument(
        "--hint",
        default=None,
        metavar="TEXT",
        help="Extra context for the model, included before the diff.",
    )
    parser.add_argument(
        "--no-body",
        action="store_true",
        help="Request a single-line subject and drop any body.",
    )
    parser.add_argument(
        "--type",
        default=None,
        help=(
            "Require a Conventional Commits type "
            "(feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert)."
        ),
    )
    parser.add_argument(
        "--scope",
        default=None,
        help="Require a Conventional Commits scope.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Ollama model (env AI_COMMIT_MODEL, default {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--host",
        default=None,
        help=f"Ollama base URL (env OLLAMA_HOST, default {DEFAULT_HOST}).",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=None,
        help=(
            "Maximum characters of textual diff to send "
            f"(env AI_COMMIT_MAX_CHARS, default {DEFAULT_MAX_CHARS})."
        ),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help=(f"HTTP timeout in seconds (env AI_COMMIT_TIMEOUT, default {int(DEFAULT_TIMEOUT)})."),
    )
    parser.add_argument(
        "--cwd",
        type=Path,
        default=None,
        help="Repository directory (default: the current directory).",
    )
    subparsers = parser.add_subparsers(dest="command")
    hook_parser = subparsers.add_parser(
        "hook",
        help="Install, remove, or inspect the prepare-commit-msg hook.",
    )
    hook_sub = hook_parser.add_subparsers(dest="hook_command", required=True)

    install_parser = hook_sub.add_parser(
        "install",
        help="Write the prepare-commit-msg hook into this repository.",
    )
    install_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace a hook that ai-commit did not install, after saving a backup.",
    )
    _add_hook_cwd(install_parser)

    uninstall_parser = hook_sub.add_parser(
        "uninstall",
        help="Remove the ai-commit prepare-commit-msg hook.",
    )
    _add_hook_cwd(uninstall_parser)

    status_parser = hook_sub.add_parser(
        "status",
        help="Report whether the ai-commit prepare-commit-msg hook is installed.",
    )
    status_parser.add_argument(
        "--json",
        action="store_true",
        help="Print the status as JSON.",
    )
    _add_hook_cwd(status_parser)
    return parser


def _add_hook_cwd(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--cwd",
        type=Path,
        default=argparse.SUPPRESS,
        help="Repository directory (default: the current directory).",
    )


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        return 1
    try:
        if getattr(args, "command", None) == "hook":
            return run_hook(args)
        return run(args)
    except AiCommitError as exc:
        print(f"ai-commit: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ai-commit: interrupted", file=sys.stderr)
        return 130


def run_hook(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd) if getattr(args, "cwd", None) is not None else Path.cwd()
    if args.hook_command == "install":
        path = install_hook(cwd, force=args.force)
        _write_stdout(f"Installed prepare-commit-msg hook at {path}.")
        return 0
    if args.hook_command == "uninstall":
        result = uninstall_hook(cwd)
        if result == "not_installed":
            _write_stdout("prepare-commit-msg hook is not installed.")
        elif result == "restored":
            _write_stdout("Removed the ai-commit hook and restored prepare-commit-msg.bak.")
        else:
            _write_stdout("Removed the ai-commit prepare-commit-msg hook.")
        return 0
    status, path = hook_status(cwd)
    sys.stdout.write(format_status(status, path, as_json=args.json))
    return 0


def run(args: argparse.Namespace) -> int:
    if args.dry_run and args.commit:
        raise AiCommitError("Use either --dry-run or --commit, not both.")
    hint = _resolve_hint(args.hint)
    commit_type = _resolve_type(args.type)
    scope = _resolve_scope(args.scope, commit_type=commit_type)
    model = _resolve_model(args.model)
    host = normalize_host(_resolve_host(args.host))
    max_chars = _resolve_max_chars(args.max_chars)
    timeout = _resolve_timeout(args.timeout)
    repo = ensure_repository(Path(args.cwd) if args.cwd is not None else Path.cwd())
    prepared = prepare_diff(repo, max_chars=max_chars)
    system_prompt = build_system_prompt(
        no_body=args.no_body,
        commit_type=commit_type,
        scope=scope,
    )
    user_prompt = build_user_prompt(prepared, hint=hint)
    if args.dry_run:
        sys.stdout.write(
            format_dry_run(
                model=model,
                host=host,
                user_prompt=user_prompt,
                system_prompt=system_prompt,
            )
        )
        return 0

    raw = chat(
        host=host,
        model=model,
        system=system_prompt,
        user=user_prompt,
        timeout=timeout,
    )
    message = clean_message(
        raw,
        no_body=args.no_body,
        commit_type=commit_type,
        scope=scope,
    )
    if message is None:
        print(
            "ai-commit: model output was not usable; using a fallback message.",
            file=sys.stderr,
        )
        message = fallback_message(
            prepared.paths,
            no_body=args.no_body,
            commit_type=commit_type,
            scope=scope,
        )
    _write_stdout(message)
    if not args.commit:
        return 0
    if not _confirmed(args.yes):
        raise AiCommitError("Commit cancelled.")
    summary = commit_index(repo, message)
    if summary:
        _write_stdout(summary)
    return 0


def _confirmed(assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        raise AiCommitError(
            "Refusing to commit without confirmation when stdin is not a terminal. "
            "Pass --yes to commit."
        )
    try:
        answer = input("Commit with this message? [y/N] ")
    except EOFError as exc:
        raise AiCommitError(
            "Refusing to commit without confirmation. Pass --yes to commit."
        ) from exc
    return answer.strip().lower() in {"y", "yes"}


def _resolve_hint(flag: str | None) -> str | None:
    if flag is None:
        return None
    text = flag.strip()
    if not text:
        raise AiCommitError("--hint must not be empty or whitespace.")
    return text


def _resolve_type(flag: str | None) -> str | None:
    if flag is None:
        return None
    text = flag.strip().lower()
    if text not in COMMIT_TYPES:
        allowed = ", ".join(COMMIT_TYPES)
        raise AiCommitError(f"--type must be one of {allowed}, got {flag!r}.")
    return text


def _resolve_scope(flag: str | None, *, commit_type: str | None) -> str | None:
    if flag is None:
        return None
    text = flag.strip()
    if not text:
        raise AiCommitError("--scope must not be empty or whitespace.")
    if "(" in text or ")" in text or "\n" in text or "\r" in text:
        raise AiCommitError("--scope must not contain parentheses or newlines.")
    type_name = commit_type if commit_type is not None else max(COMMIT_TYPES, key=len)
    prefix = f"{type_name}({text})!: "
    if len(prefix) >= MAX_SUBJECT_LEN - 1:
        raise AiCommitError(
            f"--scope is too long to keep the subject within {MAX_SUBJECT_LEN} characters."
        )
    return text


def _resolve_model(flag: str | None) -> str:
    if flag is not None:
        value = flag.strip()
    else:
        value = os.environ.get("AI_COMMIT_MODEL", "").strip() or DEFAULT_MODEL
    if not value:
        raise AiCommitError("Model name is empty. Set --model or AI_COMMIT_MODEL.")
    return value


def _resolve_host(flag: str | None) -> str:
    if flag is not None:
        return flag
    return os.environ.get("OLLAMA_HOST", "").strip() or DEFAULT_HOST


def _resolve_max_chars(flag: int | None) -> int:
    if flag is not None:
        value = flag
        label = "--max-chars"
    else:
        raw = os.environ.get("AI_COMMIT_MAX_CHARS")
        if raw is None or raw.strip() == "":
            return DEFAULT_MAX_CHARS
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise AiCommitError(
                f"AI_COMMIT_MAX_CHARS must be a positive integer, got {raw!r}."
            ) from exc
        label = "AI_COMMIT_MAX_CHARS"
    if value < 1:
        raise AiCommitError(f"{label} must be a positive integer.")
    return value


def _resolve_timeout(flag: float | None) -> float:
    if flag is not None:
        value = flag
        label = "--timeout"
    else:
        raw = os.environ.get("AI_COMMIT_TIMEOUT")
        if raw is None or raw.strip() == "":
            return DEFAULT_TIMEOUT
        try:
            value = float(raw.strip())
        except ValueError as exc:
            raise AiCommitError(
                f"AI_COMMIT_TIMEOUT must be a positive number of seconds, got {raw!r}."
            ) from exc
        label = "AI_COMMIT_TIMEOUT"
    if not math.isfinite(value) or value <= 0:
        raise AiCommitError(f"{label} must be a positive number of seconds.")
    return value


def _write_stdout(text: str) -> None:
    sys.stdout.write(text if text.endswith("\n") else text + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
