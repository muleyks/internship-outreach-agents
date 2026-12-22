from __future__ import annotations

import argparse
import sys
from pathlib import Path

from outreach import demo
from outreach.pipeline import run
from outreach.store import save_source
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

    args = parser.parse_args(argv)
    return args.handler(args)


def _demo(args: argparse.Namespace) -> int:
    result = run(demo.URL, demo.CV, demo.demo_agents())
    if result.email:
        print(result.email.render())
        return 0
    print("No email:", result.match.reason, *result.problems, sep="\n")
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
    result = search_papers(args.query)
    for paper in result.papers:
        save_source(paper)
        print(f"{paper.text.splitlines()[0]}\n  {paper.url}")
    for failure in result.failures:
        print(f"Could not search {failure}", file=sys.stderr)
    return 0 if result.papers else 1


if __name__ == "__main__":
    raise SystemExit(main())
