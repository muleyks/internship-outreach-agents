# internship-outreach-agents

A command-line tool that researches one organisation, looks for a real link between its work and
your CV, and writes a short email in which every claim can be traced to a source.

**Status:** stage 2 of 8. The tool can read pages and search papers. The agents are still fictional, with no
LLM calls yet.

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

## Private data

Your CV, real emails and API keys live in `~/.outreach`, never in this repository. The tool refuses
to start if that folder is inside a git repository.
