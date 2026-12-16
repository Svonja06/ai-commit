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


def build_user_prompt(prepared: PreparedDiff) -> str:
    """Build the user message: file summary, truncation note, and textual diff."""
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
    lines.append("")
    if prepared.diff_text.strip():
        lines.append("Diff:")
        lines.append(prepared.diff_text.rstrip("\n"))
    else:
        lines.append("No textual diff is included.")
    return "\n".join(lines).rstrip() + "\n"


def format_dry_run(*, model: str, host: str, user_prompt: str) -> str:
    """Show the model, host, and the two prompt parts that would be sent."""
    prompt = user_prompt if user_prompt.endswith("\n") else user_prompt + "\n"
    system = SYSTEM_PROMPT.rstrip() + "\n"
    return f"model: {model}\nhost: {host}\n\n--- system ---\n{system}\n--- user ---\n{prompt}"
