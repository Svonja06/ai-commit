"""User prompt contents: summaries, the diff, and the truncation note."""

from __future__ import annotations

from ai_commit.prompt import SYSTEM_PROMPT, build_system_prompt, build_user_prompt, format_dry_run
from ai_commit.staged import PreparedDiff


def _prepared(
    *,
    headlines: tuple[str, ...] = (
        "added: app.py",
        "lockfile added: poetry.lock (+10/-1)",
    ),
    diff_text: str = "diff --git a/app.py b/app.py\n+hello\n",
    max_chars: int = 12000,
    omitted_chars: int = 0,
    paths: tuple[str, ...] = ("app.py", "poetry.lock"),
) -> PreparedDiff:
    return PreparedDiff(
        headlines=headlines,
        diff_text=diff_text,
        max_chars=max_chars,
        omitted_chars=omitted_chars,
        paths=paths,
    )


def test_prompt_lists_files_and_includes_the_diff() -> None:
    prompt = build_user_prompt(_prepared())
    assert "added: app.py" in prompt
    assert "lockfile added: poetry.lock (+10/-1)" in prompt
    assert "diff --git a/app.py" in prompt
    assert "truncated" not in prompt
    assert "No textual diff is included." not in prompt


def test_prompt_notes_truncation_and_the_character_budget() -> None:
    prepared = _prepared(diff_text="abc\n", max_chars=500, omitted_chars=80)
    prompt = build_user_prompt(prepared)
    assert "textual diff was truncated to 4 characters" in prompt
    assert "limit 500" in prompt
    assert "80 characters omitted" in prompt


def test_prompt_without_a_textual_diff() -> None:
    prepared = _prepared(diff_text="", headlines=("binary added: logo.png",))
    prompt = build_user_prompt(prepared)
    assert "No textual diff is included." in prompt
    assert "binary added: logo.png" in prompt


def test_dry_run_shows_model_host_and_both_prompts() -> None:
    text = format_dry_run(model="demo:1b", host="http://127.0.0.1:9", user_prompt="Staged files:\n")
    assert text.startswith("model: demo:1b\nhost: http://127.0.0.1:9\n")
    assert "--- system ---" in text
    assert SYSTEM_PROMPT.splitlines()[0] in text
    assert "--- user ---" in text
    assert "Staged files:" in text


def test_system_prompt_asks_for_a_conventional_message() -> None:
    assert "Conventional Commits" in SYSTEM_PROMPT
    assert "72 characters" in SYSTEM_PROMPT
    assert "code fences" in SYSTEM_PROMPT


def test_hint_is_a_context_section_before_the_diff() -> None:
    prompt = build_user_prompt(_prepared(), hint="  callers need a bounded wait  ")
    context = prompt.index("Context:\ncallers need a bounded wait")
    diff = prompt.index("\nDiff:\n")
    assert context < diff
    assert "added: app.py" in prompt[:context]


def test_multiline_hint_stays_before_a_missing_diff() -> None:
    prepared = _prepared(diff_text="", headlines=("binary added: logo.png",))
    prompt = build_user_prompt(prepared, hint="first reason\nsecond reason")
    context = prompt.index("Context:\nfirst reason\nsecond reason")
    missing = prompt.index("No textual diff is included.")
    assert context < missing
    assert "binary added: logo.png" in prompt[:context]


def test_hint_stays_before_a_truncated_diff() -> None:
    prepared = _prepared(diff_text="abc\n", max_chars=500, omitted_chars=80)
    prompt = build_user_prompt(prepared, hint="why this changed")
    note = prompt.index("textual diff was truncated")
    context = prompt.index("Context:\nwhy this changed")
    diff = prompt.index("\nDiff:\n")
    assert note < context < diff


def test_hint_is_omitted_when_absent() -> None:
    assert "Context:" not in build_user_prompt(_prepared())
    assert "Context:" not in build_user_prompt(_prepared(), hint="   ")


def test_system_prompt_is_unchanged_without_constraints() -> None:
    assert build_system_prompt() == SYSTEM_PROMPT


def test_system_prompt_adds_type_scope_and_no_body() -> None:
    text = build_system_prompt(no_body=True, commit_type="fix", scope="cli")
    assert text.startswith(SYSTEM_PROMPT.rstrip())
    assert "Additional constraints:" in text
    assert "type must be fix" in text
    assert "scope must be cli" in text
    assert "output only a single subject line; do not include a body" in text


def test_dry_run_uses_the_given_system_prompt() -> None:
    text = format_dry_run(
        model="demo:1b",
        host="http://127.0.0.1:9",
        user_prompt="Context:\nreason\n\nDiff:\n+x\n",
        system_prompt="system plus constraints\n",
    )
    assert "--- system ---" in text
    assert "system plus constraints" in text
    assert "--- user ---" in text
    assert text.index("--- system ---") < text.index("system plus constraints")
    assert text.index("--- user ---") < text.index("Context:\nreason")
