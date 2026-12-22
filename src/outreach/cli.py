from __future__ import annotations

import argparse

from outreach import demo
from outreach.pipeline import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="outreach")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run the whole pipeline with fictional data")
    parser.parse_args(argv)

    result = run(demo.URL, demo.CV, demo.demo_agents())
    if result.email:
        print(result.email.render())
        return 0
    print("No email:", result.match.reason, *result.problems, sep="\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
