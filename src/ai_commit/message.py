"""Turn model output into a Conventional Commits message."""

from __future__ import annotations

import re

MAX_SUBJECT_LEN = 72
_MAX_BODY_LINES = 8
_MAX_BODY_CHARS = 500

COMMIT_TYPES = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)
_TYPES = "|".join(COMMIT_TYPES)
_SUBJECT = re.compile(
    rf"^(?P<type>{_TYPES})(?P<scope>\([^)\n]+\))?(?P<bang>!)?:\s*(?P<subject>.+)$",
    re.IGNORECASE,
)

FALLBACK_SUBJECT = "chore: update files"


def clean_message(
    raw: str,
    *,
    no_body: bool = False,
    commit_type: str | None = None,
    scope: str | None = None,
) -> str | None:
    """Return a normalized message, or None when the model output is not usable.

    Fences and wrapping quotes are removed, the subject line is forced to
    ``MAX_SUBJECT_LEN`` characters, and a blank line separates the body.
    ``commit_type`` and ``scope`` replace the type and scope on that line.
    ``no_body`` keeps the subject line only.
    """
    if not raw or not raw.strip():
        return None
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    text = strip_wrapping_quotes(strip_fences(text))
    text = strip_fences(text).strip()
    if not text:
        return None

    lines = text.splitlines()
    start: int | None = None
    subject: str | None = None
    for index, line in enumerate(lines):
        candidate = line.strip()
        if candidate.startswith(("- ", "* ")):
            candidate = candidate[2:].strip()
        normalized = normalize_subject(candidate, commit_type=commit_type, scope=scope)
        if normalized is not None:
            start = index
            subject = normalized
            break
    if subject is None or start is None:
        return None
    if no_body:
        return f"{subject}\n"

    body_lines: list[str] = []
    for line in lines[start + 1 :]:
        if line.strip().startswith(("```", "~~~")):
            break
        body_lines.append(line.rstrip())
    while body_lines and body_lines[0] == "":
        body_lines.pop(0)
    while body_lines and body_lines[-1] == "":
        body_lines.pop()
    body = shorten_body("\n".join(body_lines))
    if body:
        return f"{subject}\n\n{body}\n"
    return f"{subject}\n"


def fallback_message(
    paths: list[str] | tuple[str, ...],
    *,
    no_body: bool = False,
    commit_type: str | None = None,
    scope: str | None = None,
) -> str:
    """Plain message used only when the model returns nothing usable."""
    subject = _fallback_subject(commit_type, scope)
    if no_body or not paths:
        return subject + "\n"
    shown = list(paths[:5])
    extra = len(paths) - len(shown)
    listing = ", ".join(shown)
    if extra:
        listing += f", and {extra} more"
    return f"{subject}\n\nUpdate {listing}.\n"


def normalize_subject(
    line: str,
    *,
    commit_type: str | None = None,
    scope: str | None = None,
) -> str | None:
    """Normalize one subject line, or return None if it is not conventional."""
    text = strip_wrapping_quotes(line.strip().strip("`").strip())
    match = _SUBJECT.match(text)
    if match is None:
        return None
    if commit_type is not None:
        type_name = commit_type.strip().lower()
    else:
        type_name = match.group("type").lower()
    forced_scope = scope is not None and bool(scope.strip())
    if forced_scope:
        scope_text = f"({scope.strip()})"
    else:
        scope_text = match.group("scope") or ""
    bang = match.group("bang") or ""
    subject = re.sub(r"\s+", " ", match.group("subject").strip())
    if subject.endswith(".") and not subject.endswith(".."):
        subject = subject[:-1].rstrip()
    if not subject or re.search(r"\w", subject) is None:
        return None
    prefix = _subject_prefix(type_name, scope_text, bang, force_scope=forced_scope)
    if prefix is None:
        return None
    fitted = fit_subject_line(prefix, subject)
    if len(fitted) > MAX_SUBJECT_LEN or ": " not in fitted:
        return None
    return fitted


def _fallback_subject(commit_type: str | None, scope: str | None) -> str:
    scope_text = f"({scope.strip()})" if scope is not None and scope.strip() else ""
    if commit_type is None and not scope_text:
        return FALLBACK_SUBJECT
    type_name = commit_type.strip().lower() if commit_type is not None else "chore"
    prefix = _subject_prefix(type_name, scope_text, "", force_scope=bool(scope_text))
    if prefix is None:
        prefix = f"{type_name}: "
    return fit_subject_line(prefix, "update files")


def _subject_prefix(
    type_name: str,
    scope_text: str,
    bang: str,
    *,
    force_scope: bool,
) -> str | None:
    """Build a ``type(scope)!: `` prefix that leaves room for a subject.

    A model-provided scope that does not fit is dropped. A requested scope is
    kept, dropping a breaking-change marker first when that is what makes the
    line fit. Return None when a requested scope cannot fit in the limit.
    """
    prefix = f"{type_name}{scope_text}{bang}: "
    if len(prefix) < MAX_SUBJECT_LEN - 1:
        return prefix
    if force_scope and bang:
        without_bang = f"{type_name}{scope_text}: "
        if len(without_bang) < MAX_SUBJECT_LEN - 1:
            return without_bang
    if not force_scope:
        return f"{type_name}{bang}: "
    return None


def fit_subject_line(prefix: str, subject: str) -> str:
    """Join prefix and subject so the line is at most ``MAX_SUBJECT_LEN`` characters."""
    available = MAX_SUBJECT_LEN - len(prefix)
    if available < 1:
        return prefix[:MAX_SUBJECT_LEN].rstrip()
    if len(subject) <= available:
        return prefix + subject
    clipped = subject[:available]
    space = clipped.rfind(" ")
    if space >= max(1, available // 2):
        clipped = clipped[:space]
    clipped = clipped.rstrip(" .,;:-")
    if not clipped:
        clipped = subject[:available].rstrip()
    return (prefix + clipped)[:MAX_SUBJECT_LEN].rstrip()


def shorten_body(body: str) -> str:
    """Keep the body short enough for a commit message."""
    lines = [line.rstrip() for line in body.splitlines()]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    text = "\n".join(lines[:_MAX_BODY_LINES]).strip()
    if len(text) <= _MAX_BODY_CHARS:
        return text
    clipped = text[:_MAX_BODY_CHARS]
    space = clipped.rfind(" ")
    if space >= _MAX_BODY_CHARS // 2:
        clipped = clipped[:space]
    return clipped.rstrip()


def strip_fences(text: str) -> str:
    """Remove up to three wrapping ``` or ~~~ fences."""
    current = text.strip()
    for _ in range(3):
        stripped = _strip_one_fence(current)
        if stripped is None:
            break
        current = stripped.strip()
    return current


def strip_wrapping_quotes(text: str) -> str:
    """Remove one layer of matching quotes that wrap the whole text."""
    current = text.strip()
    for _ in range(2):
        if len(current) >= 6 and current.startswith('"""') and current.endswith('"""'):
            current = current[3:-3].strip()
            continue
        if len(current) >= 6 and current.startswith("'''") and current.endswith("'''"):
            current = current[3:-3].strip()
            continue
        if len(current) >= 2 and current[0] == current[-1] and current[0] in {'"', "'"}:
            current = current[1:-1].strip()
            continue
        break
    return current


def _strip_one_fence(text: str) -> str | None:
    for marker in ("```", "~~~"):
        if not text.startswith(marker):
            continue
        rest = text[len(marker) :]
        newline = rest.find("\n")
        if newline == -1:
            return rest.strip("`~").strip()
        body = rest[newline + 1 :]
        end = body.rfind("\n" + marker)
        if end != -1:
            return body[:end]
        trimmed = body.rstrip()
        if trimmed.endswith(marker):
            return trimmed[: -len(marker)]
        return body
    return None
