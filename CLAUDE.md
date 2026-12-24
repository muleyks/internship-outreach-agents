# Notes for Claude Code

A Python CLI that prepares one evidence-checked internship email at a time. `README.md` explains the
design. Read it before changing the flow.

## Commands

```bash
source .venv/bin/activate
pytest                           # no network, no API key
ruff format . && ruff check .
outreach demo                    # the whole flow with fictional data
```

`pytest -m live` and the commands `research`, `match` and `write` call the paid API. Ask before
running them.

## Rules that must hold

- The tool never sends email. Do not add sending code.
- One organisation per run. No bulk mode, no job postings. The user fills in forms: the tool only
  prepares the text and never fills in or submits one.
- Every claim needs a word-for-word quote from a saved source or the CV.
- The researcher reads untrusted web pages. It must never receive the CV or a tool that writes or
  sends anything.
- Respect robots.txt. Never work around a login or a CAPTCHA.
- Private data stays in `~/.outreach` and `~/Documents/outreach-mails`. Use the fictional data
  from `src/outreach/demo.py` in tests and docs. Never skip the pre-commit hook.

## How to change things

- Enforce a critical rule in code (`src/outreach/guards/`), not only in a prompt.
- A new guard needs a test that makes the mistake it should catch. Switch the guard off once to see
  that test fail.
- `pipeline.py` decides the order of the steps, not a model.
- If a command or a rule changes, update `README.md` too.
