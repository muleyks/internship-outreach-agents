# internship-outreach-agents

A command-line tool that researches one organisation, looks for a real link between its work and
your CV, and writes a short email in which every claim can be traced to a source.

**Status:** stage 3 of 8. The researcher is a real agent. The matcher, writer and auditor are still
fictional.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks   # turns on the private-data check before each commit
```

## Try it

```bash
outreach demo                          # fictional company and CV, no API key needed
outreach read https://example.com      # read one page and save it as a source
outreach papers "wind power forecasting"
pytest
```

## Reading pages

The reader follows robots.txt, waits between requests and never tries to get past a login or a
CAPTCHA. When it cannot read a page it says why, and you can paste the text yourself:

```bash
outreach read https://example.com/team --text-file team.txt
```

## Researching an organisation

Put `ANTHROPIC_API_KEY=...` in the file `~/.outreach/.env`, then run:

```bash
outreach research https://example.com
```

The researcher is a Claude agent that chooses which pages to open. It uses `claude-opus-5-6`, and
one run can cost at most $1.50. Web pages can contain instructions aimed at AI tools, so the code
limits what the agent can do even if a page takes it over:

- it never receives your CV and has no tool that sends anything
- it opens only the organisation's own site, or a site you add with `--allow`
- a claim is saved only if its quote is in the source word for word

`tests/test_injection.py` plays an agent that obeys the attacker. `pytest -m live` runs the same
attack page against the real model and costs a little money.

A quote proves that the words are on the page, not that the page is true or that the claim follows
from them.

## Private data

Your CV, real emails and API keys live in `~/.outreach`, never in this repository. The tool refuses
to start if that folder is inside a git repository.
