from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from outreach import demo
from outreach.agents.auditor import ClaudeAuditor
from outreach.agents.matcher import ClaudeMatcher
from outreach.agents.researcher import ClaudeResearcher, ResearchFailed
from outreach.agents.writer import ClaudeWriter
from outreach.llm import Budget, BudgetExceeded, Llm, NoAnswer
from outreach.models import Brief, Email, Profile, SavedDraft
from outreach.paths import private_dir
from outreach.pipeline import Revision, run, write_email
from outreach.store import (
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
    research.set_defaults(handler=_research)

    cv = commands.add_parser("cv", help="save your CV (PDF or text) for the later steps")
    cv.add_argument("file", type=Path)
    cv.set_defaults(handler=_cv)

    match = commands.add_parser("match", help="link saved research to your CV (uses the API)")
    match.add_argument("organisation", help="the name that 'outreach research' printed")
    match.set_defaults(handler=_match)

    profile = commands.add_parser("profile", help="save who you are and what you look for")
    profile.add_argument("--name", required=True)
    profile.add_argument("--about", required=True, help="one or two sentences, with your dates")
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
    write.set_defaults(handler=_write)

    show = commands.add_parser("show", help="show the last draft again, free of charge")
    show.add_argument("organisation")
    show.set_defaults(handler=_show)

    args = parser.parse_args(argv)
    return args.handler(args)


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
    urls = {source.id: source.url for source in research.sources}
    print(research.organisation)
    for claim in research.claims:
        print(f'\n- {claim.text}\n  "{claim.quote}"\n  {urls[claim.source_id]}')
    for note in research.notes:
        print(f"\n! {note}")
    print(f"\nSaved to {save_research(research)}")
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
        print("No saved research with that name. Run: outreach research URL", file=sys.stderr)
        return 1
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
    if match.decision == "skip":
        print(f"Do not write.\n{match.reason}")
        return 0
    claim = next(claim for claim in research.claims if claim.id == match.claim_id)
    print(f'They: {claim.text}\n  "{claim.quote}"')
    for fact in match.cv_facts:
        print(f'You:  {fact.text}\n  "{fact.quote}"')
    print(f"Link: {match.reason}")
    print(f"To learn: {match.to_learn}")
    return 0


def _profile(args: argparse.Namespace) -> int:
    path = save_profile(Profile(name=args.name, about=args.about))
    print(f"Saved to {path}")
    return 0


def _write(args: argparse.Namespace) -> int:
    research, match = load_research(args.organisation), load_match(args.organisation)
    cv, profile = load_cv(), load_profile()
    if research is None or match is None or cv is None:
        print("Run first: outreach research, outreach cv, outreach match", file=sys.stderr)
        return 1
    if profile is None:
        print("No profile yet. See: outreach profile --help", file=sys.stderr)
        return 1
    if match.decision == "skip":
        print(f"Do not write.\n{match.reason}")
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
    writer = ClaudeWriter(llm, load_examples(research.organisation))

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
    return _show(args)


def _show(args: argparse.Namespace) -> int:
    draft = load_draft(args.organisation)
    if draft is None:
        print("No saved draft. Run: outreach write", file=sys.stderr)
        return 1
    if not draft.passed:
        print("DID NOT PASS THE CHECKS. Do not send it like this.", *draft.problems, sep="\n- ")
        print()
    print(draft.email.render())
    print(f"\n---\n{len(draft.email.body.split())} words. Evidence:")
    for used in dict.fromkeys(name for s in draft.email.sentences for name in s.evidence):
        print(f'- {used}: "{draft.evidence.get(used, "missing")}"')
    if draft.warnings:
        print("\nNotes on style, for you to decide:", *draft.warnings, sep="\n- ")
    return 0 if draft.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
