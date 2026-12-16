"""Message cleanup: fences, quotes, subject length, and the fallback."""

from __future__ import annotations

from ai_commit.message import (
    MAX_SUBJECT_LEN,
    clean_message,
    fallback_message,
    normalize_subject,
)


def test_plain_message_keeps_subject_and_body() -> None:
    raw = "feat(cli): add dry run\n\nShow the prompt without calling the model.\n"
    assert clean_message(raw) == raw


def test_strips_code_fences_and_quotes() -> None:
    fenced = "```commit\nfeat(api): add health route\n\nExpose a simple health check.\n```"
    quoted = '"fix: close the race\n\nTake the lock before reading the counter."'
    fenced_message = "feat(api): add health route\n\nExpose a simple health check.\n"
    quoted_message = "fix: close the race\n\nTake the lock before reading the counter.\n"
    assert clean_message(fenced) == fenced_message
    assert clean_message(quoted) == quoted_message


def test_strips_tilde_fence_and_triple_quotes() -> None:
    fenced = "~~~\nchore: tidy imports\n\nGroup the standard library imports.\n~~~"
    quoted = '"""docs: update readme\n\nClarify the install command.\n"""'
    assert clean_message(fenced) == "chore: tidy imports\n\nGroup the standard library imports.\n"
    assert clean_message(quoted) == "docs: update readme\n\nClarify the install command.\n"


def test_skips_preamble_and_inserts_blank_line() -> None:
    raw = "Sure, here is a commit message:\n\nfeat: add parser\nParse name-status output.\n"
    assert clean_message(raw) == "feat: add parser\n\nParse name-status output.\n"


def test_lowercases_type_preserves_scope_and_drops_period() -> None:
    assert normalize_subject("Fix(API): Handle timeout.") == "fix(API): Handle timeout"
    assert normalize_subject("feat!: drop legacy flag") == "feat!: drop legacy flag"
    assert normalize_subject("feat:add widget") == "feat: add widget"


def test_subject_at_limit_is_kept_and_over_limit_is_trimmed() -> None:
    exact = "a" * (MAX_SUBJECT_LEN - len("feat: "))
    assert clean_message(f"feat: {exact}") == f"feat: {exact}\n"
    longer = clean_message("feat: " + "a" * 200)
    assert longer is not None
    assert len(longer.splitlines()[0]) <= MAX_SUBJECT_LEN
    assert longer.splitlines()[0].startswith("feat: ")


def test_subject_trim_keeps_whole_words() -> None:
    message = clean_message("feat: " + "alpha " * 30)
    assert message is not None
    subject = message.splitlines()[0]
    assert len(subject) <= MAX_SUBJECT_LEN
    assert subject.endswith("alpha")


def test_drops_an_oversized_scope_rather_than_exceeding_the_limit() -> None:
    scope = "s" * 80
    message = clean_message(f"feat({scope}): add a tiny thing")
    assert message is not None
    assert message.startswith("feat: add a tiny thing")
    assert len(message.splitlines()[0]) <= MAX_SUBJECT_LEN


def test_unusable_output_is_none() -> None:
    assert clean_message("") is None
    assert clean_message("   \n") is None
    assert clean_message("I cannot help with that.") is None
    assert clean_message("```\nnope\n```") is None
    assert clean_message("feat:") is None
    assert clean_message('feat: "') is None


def test_bullet_subject_is_accepted() -> None:
    assert clean_message("- feat: add widget\n\nShip the widget.\n") == (
        "feat: add widget\n\nShip the widget.\n"
    )


def test_fallback_lists_paths_under_a_plain_subject() -> None:
    message = fallback_message(["a.py", "b.py"])
    assert message.startswith("chore: update files\n\n")
    assert "a.py" in message
    assert "b.py" in message
    many = fallback_message([f"f{i}.py" for i in range(8)])
    assert "and 3 more" in many
    assert fallback_message([]) == "chore: update files\n"
