# ai-commit

[![CI](https://github.com/Svonja06/ai-commit/actions/workflows/ci.yml/badge.svg)](https://github.com/Svonja06/ai-commit/actions/workflows/ci.yml)

Draft a [Conventional Commits](https://www.conventionalcommits.org/) message from the staged diff using a local [Ollama](https://ollama.com/) model.

`ai-commit` reads `git diff --staged`, sends that diff to the Ollama HTTP API on your machine, and prints a message shaped like:

```text
type(scope): subject

Short body explaining why.
```

The subject line is kept to 72 characters. Scope is optional. The diff stays on the host you configure (localhost by default).

## Install

Python 3.11 or newer. [pipx](https://pipx.pypa.io/) keeps the CLI in its own environment:

```bash
pipx install "git+https://github.com/Svonja06/ai-commit.git"
```

From a checkout:

```bash
pipx install .
```

Ollama needs to be running and the model needs to be pulled before you ask for a message:

```bash
ollama pull qwen2.5-coder:7b
```

## Usage

Stage the changes you want described, then run the tool:

```bash
git add src/app.py
ai-commit
```

Example of the message printed on stdout:

```text
feat(app): add timeout helper

Give callers a bounded wait so a stalled peer cannot hang the process.
```

`--dry-run` prints the prompt that would be sent and does not call the model:

```text
$ ai-commit --dry-run
model: qwen2.5-coder:7b
host: http://localhost:11434

--- system ---
You write a single git commit message in Conventional Commits form.
...

--- user ---
Staged files (lockfiles and binary files are listed as summaries):
- lockfile added: package-lock.json (+1/-0)
- added: src/app.py

Diff:
diff --git a/src/app.py b/src/app.py
...
```

Create the commit with the suggested message. The default confirmation is No; `--yes` skips the prompt:

```bash
ai-commit --commit
ai-commit --commit --yes
```

Steer the draft from the CLI:

```bash
ai-commit --hint "callers need a bounded wait"
ai-commit --type fix --scope cli
ai-commit --no-body
ai-commit --type feat --scope cli --no-body --hint "scripted commits need a subject only"
```

`--hint` adds a context section before the diff. `--type` and `--scope` require that Conventional Commits type and scope on the subject line. `--no-body` asks for the subject only. A blank hint is rejected. `--type` must be one of `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, or `revert` (case does not matter). A scope must be non-empty after trimming and must not contain parentheses or newlines. A scope that cannot fit in the 72-character subject is rejected.

`--commit` runs `git commit -F -` with the message on stdin.

| Flag | Meaning |
| --- | --- |
| `--dry-run` | Print the prompt and diff summary. Do not call Ollama. |
| `--commit` | Commit after a `y/N` confirmation. |
| `--yes`, `-y` | Skip that confirmation. |
| `--hint TEXT` | Extra context for the model, placed before the diff. |
| `--no-body` | Ask for a subject line only, and drop any body. |
| `--type TYPE` | Require one Conventional Commits type. |
| `--scope SCOPE` | Require a Conventional Commits scope. |
| `--model` | Ollama model name. |
| `--host` | Ollama base URL. |
| `--max-chars` | Maximum characters of textual diff to send. |
| `--timeout` | HTTP timeout in seconds. |
| `--cwd` | Repository directory. Defaults to the current directory. |

Large textual diffs are cut to `--max-chars` (default 12000) and the prompt says how much was omitted. Lockfiles (`package-lock.json`, `go.sum`, `*.lock`, and similar) and binary files are summarized with their path and, for lockfiles, the added and deleted line counts. Their full contents are left out of the prompt.

The model reply is cleaned before it is printed: code fences and wrapping quotes come off, and the subject line is limited to 72 characters. `--type` and `--scope` replace the type and scope on that line. `--no-body` leaves the subject only. If the reply has no usable conventional subject, ai-commit prints `chore: update files` (using `--type` and `--scope` when those flags are set) and says so on stderr. With `--no-body`, that fallback is a single line.

The process exits with a non-zero status, and a short message on stderr, when the directory is not a git repository, nothing is staged, Ollama cannot be reached, the request times out, or the model is missing.

## Environment variables

Flags override these. Unset variables use the defaults.

| Variable | Default | Used when |
| --- | --- | --- |
| `AI_COMMIT_MODEL` | `qwen2.5-coder:7b` | `--model` is omitted |
| `OLLAMA_HOST` | `http://localhost:11434` | `--host` is omitted |
| `AI_COMMIT_MAX_CHARS` | `12000` | `--max-chars` is omitted |
| `AI_COMMIT_TIMEOUT` | `120` | `--timeout` is omitted |

`OLLAMA_HOST` may be a full URL (`http://127.0.0.1:11434`) or `host:port`. A missing scheme is treated as `http://`.

The client calls `POST /api/chat` with `"stream": false`.

## Git alias and hook

Alias that commits after the usual confirmation:

```bash
git config --global alias.aic '!ai-commit --commit'
```

Then `git aic` and `git aic --yes` behave like `ai-commit --commit`.

`prepare-commit-msg` hook that fills the message for a plain `git commit`. Merge commits, amends, and commits that already pass `-m` or `-F` are left alone:

```sh
#!/bin/sh
# .git/hooks/prepare-commit-msg
if [ -n "$2" ]; then
  exit 0
fi
ai-commit > "$1"
```

Make the hook executable (`chmod +x .git/hooks/prepare-commit-msg`). If Ollama is unreachable, the hook fails and Git stops the commit so you can write the message yourself.

## Privacy

The staged diff is sent only to the Ollama host you configure. The default host is `http://localhost:11434`, so the diff stays on this machine. Set `--host` or `OLLAMA_HOST` to another machine only when that machine should receive the diff. ai-commit does not call a hosted model API.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check src tests
pytest
```

Tests use temporary git repositories and mocked HTTP responses. They do not contact Ollama or any other network service.

## License

MIT. See [LICENSE](LICENSE).
