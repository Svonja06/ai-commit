"""User-facing failures for the ai-commit CLI."""


class AiCommitError(Exception):
    """Expected failure whose message is safe to print on stderr."""
