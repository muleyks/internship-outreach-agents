# internship-outreach-agents

A command-line tool that researches one organisation, looks for a real link between its work and
your CV, and prepares a short cold email in which every claim can be traced to a source. It cannot
send anything: you read the email and send it yourself.

## The problem

I am looking for an Erasmus+ internship and wanted to write to people directly. A good cold email
takes an hour of reading. An LLM writes one in seconds, but it praises the company in stock phrases,
makes up facts, and invents experience you do not have. The reader notices, and your name is under
it.

This project uses LLM agents for the reading and writing, and does not trust them. The rules that
matter are enforced in code, not only asked for in a prompt:

| Rule | How it is enforced |
| --- | --- |
| No claim without a source | A claim is saved only if its quote is in the page or CV word for word |
| No email goes out by itself | There is no sending code, and a test fails if a mail library is imported |
| Not twice to the same people | It refuses to write to an organisation you already recorded as sent |
| No private data on GitHub | A pre-commit hook and CI scan for CVs, keys and personal addresses |
| Web pages cannot give orders | The agent that reads the web never sees the CV and opens only known links |

## How it works

```mermaid
flowchart TD
    web[(Web pages and papers)] --> R["Researcher<br/>agent with tools"]
    R -->|claims with quotes| Q{{"Code: is each quote<br/>in the source?"}}
    Q --> M["Matcher<br/>one model call"]
    CV[(Your CV)] --> M
    M -->|no real link| X[Do not write]
    M -->|one problem, up to two experiences| W["Writer<br/>one model call"]
    F[/"You: how you found them"/] --> W
    W --> C{{"Code: length, order, numbers,<br/>addresses, stock phrases"}}
    C --> A["Auditor<br/>one model call"]
    C -->|problems| W
    A -->|problems, at most 2 revisions| W
    A -->|passed| H[/"You read, edit and send it"/]
    H --> T[("Tracking: whom, when,<br/>reply, reminder")]
```

Only the researcher is an agent in the strict sense: it decides which page to open next. The other
three are single model calls with a fixed output format, because their task needs no choices about
what to do next. Plain Python decides the order of the steps. There is no agent framework: the tool
loop is short, and writing it by hand keeps every limit in view.

Each step sees only what it needs. The researcher never gets the CV, the writer gets only the chosen
CV facts, and the auditor is not told why the others made their choices.

## Example

`outreach demo` runs the pipeline with a fictional company, a fictional CV and scripted agents, so
it needs no API key. It shows the format, not the quality of the model:

```text
To: (no published address found, look for a form on their site)
Subject: Erasmus+ internship: gearbox temperature alarms

Dear Northwind Turbines team,

I found Northwind Turbines while looking for companies that work on wind turbine faults. You flag
unusual gearbox temperatures before a turbine fails.

I'm a final-year Computer Engineering student, looking for an internship from July 2027. I built a
program that finds odd readings in pump data. Turbines are new to me, and I'd like to learn how you
decide when to raise an alarm.

Would you be open to a 15-minute call about an Erasmus+ internship?

Best regards,
Alex Doe
```

With real agents, `outreach write` also prints the quote behind every sentence.

## Setup

Python 3.11 or newer:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks   # turns on the private-data check before each commit
outreach demo
```

For real use, put `ANTHROPIC_API_KEY=...` in `~/.outreach/.env`.

## Usage

Once:

```bash
outreach cv my-cv.pdf          # saves the text without your phone number and email address
outreach profile --name "Alex Doe" \
  --about "I'm a final-year student, looking for an internship from July 2027. My CV is attached."
```

For each organisation (the start of the name is enough, if only one saved name begins with it):

```bash
outreach research https://example.com
outreach match "Example Energy"
outreach write "Example Energy" --found "I found you while looking for wind energy companies"
outreach show "Example Energy" --plain           # only the email, ready to copy
```

After you have sent it from your own mailbox:

```bash
outreach sent "Example Energy"                   # saves the date and sets a reminder
outreach list                                    # who, when, and which reminders are due
outreach reply "Example Energy" "Call on Monday"
outreach remind "Example Energy" 2027-01-20      # the default is 10 days after sending
```

A result that is already saved is shown again for free. `research`, `match` and `write` pay for a
new one only if you add `--again`, or if the last draft did not pass the checks.

### Two kinds of internship

Emails are for an Erasmus+ internship unless you say otherwise. For a mandatory summer internship,
save a second profile and add `--for summer` when you write. Each kind has its own profile, language
(Turkish for summer, or choose with `--language`) and examples (`~/.outreach/examples/summer/`), and
a summer email that mentions Erasmus is refused.

```bash
outreach profile --for summer --name "Alex Doe" \
  --about "Bilgisayar mühendisliği öğrencisiyim. Haziran 2027'de zorunlu yaz stajı arıyorum."
outreach write "Example Energy" --for summer \
  --found "Sizi rüzgar enerjisi şirketleri ararken buldum"
```

### Research

The researcher follows robots.txt, waits between requests and never tries to get past a login or a
CAPTCHA. If it cannot read a page it says so, and you can paste the text yourself:

```bash
outreach read https://example.com/team --text-file team.txt
```

If the start page itself cannot be read, the research stops before the first model call and costs
nothing.

It opens only the organisation's own site, or a site you add with `--allow`. Papers come from arXiv
and OpenAlex, and from Semantic Scholar if you add `SEMANTIC_SCHOLAR_API_KEY`.

### Match

The question is not whether you can solve what they cannot. It is whether you have a real base to
start from and something concrete to learn there. The model names the kind of link, and code
decides. The first line of the output says `WRITE` or `DO NOT WRITE`:

| Kind of link | Decision |
| --- | --- |
| a similar problem or the same method | write |
| new work, but a project or job of yours shows a skill it needs | write |
| only a shared topic, language or tool | do not write |

If the organisation accepts applications only through a form, the tool prepares the text and shows
the page, and you fill in the form yourself. It stops if they accept applications only for
advertised openings.

### Write

The email has three short parts: how you found them and what they do, who you are and why you
write, and one request for a 15-minute call. Only you know how you found them, so `--found` is
required.

Code checks what can be counted or compared: at most 10 sentences of up to 22 words each, no forced
comparisons ("both come down to"), no placeholders or stock phrases, every number and month present
in the evidence, and a recipient address that is published in a source. "I read your article" is
refused unless you pass `--confirm "I read ..."`.

The auditor judges the rest: whether a sentence says more than its evidence, and whether it is clear
at first reading. An unsupported statement, an unclear sentence or a broken rule stops the email.
Notes on style are shown to you. A rejected draft goes back to the writer at most twice.

Every email is saved as a text file in `~/Documents/outreach-mails` (`OUTREACH_MAILS` changes the
folder). An existing file is never overwritten, so your edits are safe. `outreach show` prints the
last draft again for free, and saves the file if it is missing.

Emails you like can go into `~/.outreach/examples/` as `.txt` files. The writer takes their style.

## Cost

The agents use `claude-opus-5-6`. Each command stops before it could spend more than $1.50. In the
first real runs, all on one organisation, research cost $0.37, matching $0.04 to $0.10 and writing
$0.12 to $0.22.

## Tests

```bash
pytest           # no network, no API key
pytest -m live   # a few tests against the real model, costs a little money
```

Each guardrail has tests that make the mistake it should catch. `tests/test_injection.py` plays an
agent that obeys an attacker's web page and checks that it still cannot leak the CV, open other
sites or save a claim that is not on the page.

## Limits

- A quote proves that the words are on the page, not that the page is true or that the claim follows
  from it. That second step is judged by a model, which can be wrong. Read the email before you
  send it.
- If you change the text yourself, nothing compares your version with the sources.
- Tracking knows only what you record. It does not read your mailbox.
- Pages that need JavaScript, a login or a CAPTCHA are not read.
- The real agents have been tried on one organisation so far. There is no measurement yet of how
  often the matcher or the auditor is wrong.
- It handles one organisation at a time, does not find organisations for you and has no
  graphical interface.

## Private data

Your CV, API keys and the tracking file live in `~/.outreach`, and your emails also in
`~/Documents/outreach-mails`. Neither belongs in this repository, and the tool refuses to use a
folder inside a git repository. What the agents
read is sent to the Claude API, including the text of your CV.
