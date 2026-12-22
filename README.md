# internship-outreach-agents

A command-line tool that researches one organisation, looks for a real link between its work and
your CV, and writes a short email in which every claim can be traced to a source.

**Status:** stage 1 of 8. The pipeline runs end to end with fictional demo agents. No LLM calls yet.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks   # turns on the private-data check before each commit
```

## Try it

```bash
outreach demo    # fictional company and CV, no API key needed
pytest
```

## Private data

Your CV, real emails and API keys live in `~/.outreach`, never in this repository. The tool refuses
to start if that folder is inside a git repository.
