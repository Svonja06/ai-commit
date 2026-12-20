"""Prompt text sent to the local model."""

from __future__ import annotations

from ai_commit.staged import PreparedDiff

SYSTEM_PROMPT = (
    "You write a single git commit message in Conventional Commits form.\n"
    "Output only the message. Do not add a preamble, a label, quotes, or code fences.\n"
    "\n"
    "Format:\n"
    "type(scope): subject\n"
    "\n"
    "body\n"
    "\n"
    "Rules:\n"
    "- type is one of feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert\n"
    "- scope is optional; drop the parentheses when there is no scope\n"
    "- use an imperative subject with no trailing period\n"
    "- the whole subject line is at most 72 characters\n"
    "- leave one blank line between the subject and the body\n"
    "- the body is one to three short sentences about why the change was made\n"
    "- describe the code change; lockfile and binary lines are summaries\n"
    "- mention only files that appear in the staged list\n"
    "- when the diff is truncated, use the file list and the visible portion\n"
)


def build_system_prompt(
    *,
    no_body: bool = False,
    commit_type: str | None = None,
    scope: str | None = None,
) -> str:
    """Return the system prompt, plus type, scope, and subject-only constraints."""
    if not no_body and commit_type is None and scope is None:
        return SYSTEM_PROMPT
    lines = ["Additional constraints:"]
    if commit_type is not None:
        lines.append(f"- type must be {commit_type}")
    if scope is not None:
        lines.append(f"- scope must be {scope}")
    if no_body:
        lines.append("- output only a single subject line; do not include a body")
    return SYSTEM_PROMPT.rstrip() + "\n\n" + "\n".join(lines) + "\n"


def build_user_prompt(prepared: PreparedDiff, *, hint: str | None = None) -> str:
    """Build the user message: file summary, optional context, and textual diff."""
    lines = [
        "Staged files (lockfiles and binary files are listed as summaries):",
    ]
    if prepared.headlines:
        lines.extend(f"- {headline}" for headline in prepared.headlines)
    else:
        lines.append("- (none)")
    if prepared.omitted_chars:
        lines.append("")
        lines.append(
            "Note: the textual diff was truncated to "
            f"{len(prepared.diff_text)} characters "
            f"(limit {prepared.max_chars}; {prepared.omitted_chars} characters omitted)."
        )
    if hint is not None and hint.strip():
        lines.append("")
        lines.append("Context:")
        lines.append(hint.strip())
    lines.append("")
    if prepared.diff_text.strip():
        lines.append("Diff:")
        lines.append(prepared.diff_text.rstrip("\n"))
    else:
        lines.append("No textual diff is included.")
    return "\n".join(lines).rstrip() + "\n"


def format_dry_run(
    *,
    model: str,
    host: str,
    user_prompt: str,
    system_prompt: str | None = None,
) -> str:
    """Show the model, host, and the two prompt parts that would be sent."""
    prompt = user_prompt if user_prompt.endswith("\n") else user_prompt + "\n"
    system_text = SYSTEM_PROMPT if system_prompt is None else system_prompt
    system = system_text.rstrip() + "\n"
    return f"model: {model}\nhost: {host}\n\n--- system ---\n{system}\n--- user ---\n{prompt}"
