# internship-outreach-agents

A command-line tool that researches one organisation, looks for a real link between its work and
your CV, and writes a short email in which every claim can be traced to a source.

**Status:** stage 7 of 8. The whole flow works, from research to tracking. A final clean-up is left.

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

Papers come from arXiv and OpenAlex. Semantic Scholar is searched too if you save a key as
`SEMANTIC_SCHOLAR_API_KEY=...` in the same `.env` file. Without a key it refused every request we
tried (HTTP 429), because everyone without a key shares one limit.

## Finding a real link

```bash
outreach cv my-cv.pdf          # saves the text without your phone number and email address
outreach match "Example Energy"
```

The question is not whether you can solve what they cannot. It is whether you have a real base to
start from and something concrete to learn there. The matcher sorts each possible link into one of
three kinds, and code then decides:

| Kind of link | Decision |
| --- | --- |
| a similar problem or the same method | write |
| new work, but a project or job of yours shows a skill it needs | write |
| only a shared topic, language or tool | do not write |

A link whose quote is not in your CV is never used.

## Writing the email

```bash
outreach profile --name "Alex Doe" \
  --about "I'm a final-year student, looking for an internship from July 2027."
outreach write "Example Energy" --found "I found you while looking for wind energy companies"
```

The writer drafts the whole email in three short paragraphs: how you found them and what they do,
who you are and why you write, and one request for a 15-minute call. Only you know how you found
them, so `--found` is required and the writer may not add to it. Two checks follow, and a rejected
draft goes back to the writer up to two times.

**Code** checks what can be counted or compared:

- at most 6 sentences and 300 words, at most 8 words in the subject, and no placeholders or stock
  phrases
- it opens with how you found them and their work, and ends with the only request
- every sentence names its evidence, and every number, month and link is in that evidence
- the recipient's address is published in a source, never guessed from a name
- "I read your article" is refused unless you pass `--confirm "I read your article on ..."`

**The auditor**, a separate model call, judges the rest: whether each sentence says more than its
evidence, and whether the link is explained. It never sees why the other agents made their choices.
It can be wrong, so read the email before you use it.

The auditor sorts what it finds. An unsupported statement, a result without the limit your
CV puts on it, or a broken rule stops the email. Notes on style do not: you see them below the draft
and decide. A draft that never passes is still shown, clearly marked, and `outreach show "Example Energy"` shows the last draft again for free.

The tool writes only to people. It does not search for postings or fill in forms, and it stops if an
organisation accepts applications only that way.

## Approving, sending and tracking

Add `GMAIL_ADDRESS=...` and `GMAIL_APP_PASSWORD=...` to `~/.outreach/.env`. Google creates an
[app password](https://myaccount.google.com/apppasswords) once 2-step verification is on.

```bash
outreach approve "Example Energy" --attach my-cv.pdf   # shows the exact email
outreach send "Example Energy" --to-me                 # optional: see it in your own inbox
outreach send "Example Energy"
```

To change the text, save it to a file that starts with `To:` and `Subject:` lines and approve it
with `--file mail.txt`. Code still checks the address, the lengths and placeholders, but nobody
compares your own words with the sources.

- You approve by typing the recipient's address. That works only in a terminal, not from a script.
- The approval stores a fingerprint (SHA-256) of the sender, recipient, subject, text and PDF. If
  anything differs when you send, nothing goes out. This catches mistakes, not someone who can
  already change files on your computer.
- One approval sends one email to one organisation, and a second one is refused. There is no bulk
  mode.
- If the connection breaks while sending, the tool does not try again. You look in your Sent folder
  and tell it with `outreach settle`.

```bash
outreach list                                  # who, when, and which reminders are due
outreach reply "Example Energy" "Call on Monday"
outreach remind "Example Energy" 2027-01-20    # the default is 10 days after sending
```

## Private data

Your CV, real emails and API keys live in `~/.outreach`, never in this repository. The tool refuses
to start if that folder is inside a git repository.
