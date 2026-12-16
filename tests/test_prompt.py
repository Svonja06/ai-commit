"""User prompt contents: summaries, the diff, and the truncation note."""

from __future__ import annotations

from ai_commit.prompt import SYSTEM_PROMPT, build_user_prompt, format_dry_run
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
