from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from outreach import demo, tracking
from outreach.agents.auditor import ClaudeAuditor
from outreach.agents.matcher import ClaudeMatcher
from outreach.agents.researcher import ClaudeResearcher, ResearchFailed
from outreach.agents.writer import ClaudeWriter
from outreach.llm import Budget, BudgetExceeded, Llm, NoAnswer
from outreach.models import Brief, Email, Match, Profile, Research, SavedDraft
from outreach.paths import private_dir
from outreach.pipeline import Revision, run, write_email
from outreach.store import (
    export_mail,
    find_research,
    full_name,
    load_cv,
    load_draft,
    load_examples,
    load_match,
    load_pasted,
    load_profile,
    load_research,
    save_cv,
    save_draft,
    save_match,
    save_profile,
    save_research,
    save_source,
    saved_names,
)
from outreach.tools.fetch import Fetcher, Unreadable, pasted_source
from outreach.tools.papers import search_papers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="outreach")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("demo", help="run the whole pipeline with fictional data").set_defaults(
        handler=_demo
    )

    read = commands.add_parser("read", help="read one page and save it as a source")
    read.add_argument("url")
    read.add_argument("--text-file", type=Path, help="use this text instead of opening the page")
    read.set_defaults(handler=_read)

    papers = commands.add_parser("papers", help="search arXiv, OpenAlex and Semantic Scholar")
    papers.add_argument("query")
    papers.set_defaults(handler=_papers)

    research = commands.add_parser("research", help="research one organisation (uses the API)")
    research.add_argument("url")
    research.add_argument(
        "--allow", action="append", default=[], metavar="HOST", help="another site it may read"
    )
    _add_again(research)
    research.set_defaults(handler=_research)

    cv = commands.add_parser("cv", help="save your CV (PDF or text) for the later steps")
    cv.add_argument("file", type=Path)
    cv.set_defaults(handler=_cv)

    match = commands.add_parser("match", help="link saved research to your CV (uses the API)")
    match.add_argument("organisation", help="the name, or how it starts")
    _add_again(match)
    match.set_defaults(handler=_match)

    profile = commands.add_parser("profile", help="save who you are and what you look for")
    profile.add_argument("--name", required=True)
    profile.add_argument("--about", required=True, help="one or two sentences, with your dates")
    profile.add_argument(
        "--language", choices=["en", "tr"], help="of the emails; summer: tr, erasmus: en"
    )
    _add_kind(profile)
    profile.set_defaults(handler=_profile)

    write = commands.add_parser("write", help="write the email for a saved match (uses the API)")
    write.add_argument("organisation")
    write.add_argument(
        "--found",
        required=True,
        metavar="TEXT",
        help='how you really found them, such as "I found you in the speaker list of WindEurope"',
    )
    write.add_argument(
        "--confirm",
        action="append",
        default=[],
        metavar="TEXT",
        help='something of theirs you really read or saw, such as "I read your article on drift"',
    )
    _add_kind(write)
    _add_again(write)
    write.set_defaults(handler=_write)

    show = commands.add_parser("show", help="show the last draft again and save it as a file, free")
    show.add_argument("organisation")
    show.add_argument("--plain", action="store_true", help="only the email, ready to copy")
    show.set_defaults(handler=_show)

    sent = commands.add_parser("sent", help="note that you sent the email yourself")
    sent.add_argument("organisation")
    sent.add_argument("--to", metavar="ADDRESS", help="if it differs from the draft")
    sent.add_argument("--on", type=date.fromisoformat, metavar="YYYY-MM-DD", help="default: today")
    sent.set_defaults(handler=_sent)

    commands.add_parser("list", help="who you wrote to, when, and what is due").set_defaults(
        handler=_list
    )

    reply = commands.add_parser("reply", help="note the answer you got")
    reply.add_argument("organisation")
    reply.add_argument("text")
    reply.set_defaults(handler=_reply)

    remind = commands.add_parser("remind", help="change the reminder day")
    remind.add_argument("organisation")
    remind.add_argument("day", type=date.fromisoformat, metavar="YYYY-MM-DD")
    remind.set_defaults(handler=_remind)

    args = parser.parse_args(argv)
    if hasattr(args, "organisation"):
        args.organisation = full_name(args.organisation)
    return args.handler(args)


def _add_kind(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--for",
        dest="kind",
        choices=["erasmus", "summer"],
        default="erasmus",
        help="Erasmus+ internship (default) or mandatory summer internship",
    )


def _add_again(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--again", action="store_true", help="pay for a new result although one is saved"
    )


def _free(what: str) -> None:
    print(f"{what} is already saved, so this cost nothing. For a new one, add --again.\n")


def _unknown(organisation: str) -> int:
    print(f'Nothing is saved for "{organisation}".', file=sys.stderr)
    if names := saved_names():
        print("Saved names:", *names, sep="\n  ", file=sys.stderr)
    print("For a new organisation, run: outreach research URL", file=sys.stderr)
    return 1


def _demo(args: argparse.Namespace) -> int:
    result = run(demo.URL, demo.CV, demo.PROFILE_DATA, demo.FOUND, demo.demo_agents())
    if result.email:
        print(result.email.render())
        return 0
    print("No email:", result.match.reason)
    return 1


def _read(args: argparse.Namespace) -> int:
    try:
        if args.text_file:
            source = pasted_source(args.url, args.text_file.read_text(encoding="utf-8"))
        else:
            source = Fetcher().read(args.url)
    except Unreadable as error:
        print(error, file=sys.stderr)
        if not args.text_file:
            print(
                "Open the page yourself, save its text to a file and run again with "
                "--text-file FILE.",
                file=sys.stderr,
            )
        return 1
    print(f"Saved {len(source.text)} characters to {save_source(source)}")
    return 0


def _papers(args: argparse.Namespace) -> int:
    load_dotenv(private_dir() / ".env")
    result = search_papers(args.query)
    for paper in result.papers:
        save_source(paper)
        print(f"{paper.text.splitlines()[0]}\n  {paper.url}")
    for failure in result.failures:
        print(f"Could not search {failure}", file=sys.stderr)
    return 0 if result.papers else 1


def _has_api_key() -> bool:
    env_file = private_dir() / ".env"
    load_dotenv(env_file)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    print(f"Add ANTHROPIC_API_KEY=... to {env_file} first.", file=sys.stderr)
    return False


def _research(args: argparse.Namespace) -> int:
    if not args.again and (saved := find_research(args.url)):
        _free("This research")
        return _print_research(saved)
    if not _has_api_key():
        return 1
    budget = Budget()
    researcher = ClaudeResearcher(
        Llm(anthropic.Anthropic(), budget),
        Fetcher(),
        allow=args.allow,
        pasted=load_pasted,
        on_step=lambda step: print(f"  {step}", file=sys.stderr),
    )
    try:
        research = researcher.research(args.url)
    except (ResearchFailed, anthropic.APIError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        print(f"Cost: ${budget.spent:.3f}", file=sys.stderr)
    save_research(research)
    return _print_research(research)


def _print_research(research: Research) -> int:
    urls = {source.id: source.url for source in research.sources}
    print(research.organisation)
    for claim in research.claims:
        print(f'\n- {claim.text}\n  "{claim.quote}"\n  {urls[claim.source_id]}')
    for note in research.notes:
        print(f"\n! {note}")
    print(f'\nNext: outreach match "{research.organisation}"')
    return 0


def _cv(args: argparse.Namespace) -> int:
    try:
        path = save_cv(args.file)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Saved to {path}. Open it, check the text and add when you are available.")
    return 0


def _match(args: argparse.Namespace) -> int:
    research, cv = load_research(args.organisation), load_cv()
    if research is None:
        return _unknown(args.organisation)
    if not args.again and (saved := load_match(args.organisation)):
        _free("This match")
        return _print_match(research, saved)
    if cv is None:
        print("No CV yet. Run: outreach cv FILE", file=sys.stderr)
        return 1
    if not _has_api_key():
        return 1
    budget = Budget()
    try:
        match = ClaudeMatcher(Llm(anthropic.Anthropic(), budget)).match(research, cv)
    except (NoAnswer, BudgetExceeded, anthropic.APIError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        print(f"Cost: ${budget.spent:.3f}", file=sys.stderr)
    save_match(research.organisation, match)
    return _print_match(research, match)


def _print_match(research: Research, match: Match) -> int:
    if match.decision == "skip":
        print(f"DO NOT WRITE to {research.organisation}.\nWhy: {match.reason}")
        return 0
    claim = next(claim for claim in research.claims if claim.id == match.claim_id)
    print(f"WRITE to {research.organisation}. There is a real link.\n")
    if match.form:
        print(f"They accept only a form. You fill it in yourself: {match.form}\n")
    print(f'They: {claim.text}\n  "{claim.quote}"')
    for fact in match.cv_facts:
        print(f'You:  {fact.text}\n  "{fact.quote}"')
    print(f"Link: {match.reason}")
    print(f"To learn: {match.to_learn}")
    print(f'\nNext: outreach write "{research.organisation}" --found "how you found them"')
    return 0


def _profile(args: argparse.Namespace) -> int:
    try:
        profile = Profile(
            name=args.name,
            about=args.about,
            kind=args.kind,
            language=args.language or ("tr" if args.kind == "summer" else "en"),
        )
    except ValidationError as error:
        print(error.errors()[0]["msg"], file=sys.stderr)
        return 1
    path = save_profile(profile)
    print(f"Saved to {path}")
    return 0


def _write(args: argparse.Namespace) -> int:
    if _already_sent(args.organisation):
        return 1
    draft = load_draft(args.organisation)
    # A draft that failed the checks is no use to anyone, so it does not count as written.
    if draft and draft.passed and not args.again:
        _free("This email")
        return _print_draft(args.organisation, draft)
    research, match = load_research(args.organisation), load_match(args.organisation)
    cv, profile = load_cv(), load_profile(args.kind)
    if research is None:
        return _unknown(args.organisation)
    if match is None or cv is None:
        print("Run first: outreach cv, outreach match", file=sys.stderr)
        return 1
    if profile is None:
        print(f"No profile yet. Run: outreach profile --for {args.kind} ...", file=sys.stderr)
        return 1
    if match.decision == "skip":
        print(f"DO NOT WRITE to {research.organisation}.\nWhy: {match.reason}")
        return 0
    if not args.found.strip():
        print("--found is empty. Only you know how you found them.", file=sys.stderr)
        return 1
    if not _has_api_key():
        return 1
    brief = Brief(
        research=research,
        match=match,
        profile=profile,
        found=args.found,
        confirmed=args.confirm,
    )
    budget = Budget()
    llm = Llm(anthropic.Anthropic(), budget)
    writer = ClaudeWriter(llm, load_examples(research.organisation, args.kind))

    def save(email: Email, problems: list[str], warnings: list[str]) -> None:
        draft = SavedDraft(
            email=email,
            passed=not problems,
            problems=problems,
            warnings=warnings,
            evidence=brief.evidence,
        )
        save_draft(research.organisation, draft)

    def on_reject(revision: Revision) -> None:
        # Saved at once, so a draft that was paid for is not lost if a later step fails.
        save(revision.email, revision.problems, revision.warnings)
        print("Draft sent back:", *revision.problems, sep="\n  - ", file=sys.stderr)

    try:
        result = write_email(brief, cv, writer, ClaudeAuditor(llm), on_reject)
    except (NoAnswer, BudgetExceeded, anthropic.APIError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        print(f"Cost: ${budget.spent:.3f}\n", file=sys.stderr)
    if result.email:
        save(result.email, [], list(result.warnings))
    return _print_draft(research.organisation, load_draft(research.organisation))


def _show(args: argparse.Namespace) -> int:
    draft = load_draft(args.organisation)
    if draft is None:
        if load_research(args.organisation) is None:
            return _unknown(args.organisation)
        print("No saved draft. Run: outreach write", file=sys.stderr)
        return 1
    if args.plain:
        print(draft.email.render())
        return 0
    return _print_draft(args.organisation, draft)


def _print_draft(organisation: str, draft: SavedDraft) -> int:
    if not draft.passed:
        print("DID NOT PASS THE CHECKS. Do not send it like this.", *draft.problems, sep="\n- ")
        print()
    print(draft.email.render())
    print(f"\n---\n{len(draft.email.body.split())} words. Evidence:")
    for used in dict.fromkeys(name for s in draft.email.sentences for name in s.evidence):
        print(f'- {used}: "{draft.evidence.get(used, "missing")}"')
    if draft.warnings:
        print("\nNotes on style, for you to decide:", *draft.warnings, sep="\n- ")
    print(f"\nSaved to {export_mail(organisation, draft)}")
    return 0 if draft.passed else 1


def _already_sent(organisation: str) -> bool:
    row = tracking.find(organisation)
    if row:
        print(
            f"You already wrote to {row['organisation']} on {row['sent_on']}. See: outreach list",
            file=sys.stderr,
        )
    return row is not None


def _sent(args: argparse.Namespace) -> int:
    if _already_sent(args.organisation):
        return 1
    draft = load_draft(args.organisation)
    recipient = args.to
    if draft and not recipient:
        recipient = draft.email.to or draft.email.form or "a form on their site"
    if not recipient:
        print("There is no saved draft for this name. Add --to ADDRESS.", file=sys.stderr)
        return 1
    tracking.record_sent(args.organisation, recipient, args.on or date.today())
    print(f"Saved. Reminder on {tracking.find(args.organisation)['remind_on']}.")
    return 0


def _reply(args: argparse.Namespace) -> int:
    return _updated(tracking.save_reply(args.organisation, args.text))


def _remind(args: argparse.Namespace) -> int:
    return _updated(tracking.set_reminder(args.organisation, args.day))


def _updated(changed: bool) -> int:
    print("Saved." if changed else "No such email. See: outreach list")
    return 0 if changed else 1


def _list(args: argparse.Namespace) -> int:
    today = date.today().isoformat()
    for row in tracking.everything():
        print(f"{row['organisation']} <{row['recipient']}>: sent {row['sent_on']}")
        if row["reply"]:
            print(f"  Reply on {row['replied_on']}: {row['reply']}")
        elif row["remind_on"]:
            due = "DUE: no answer yet, " if row["remind_on"] <= today else ""
            print(f"  {due}reminder {row['remind_on']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
