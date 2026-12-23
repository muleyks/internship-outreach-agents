"""Mistake it prevents: paying twice for the same organisation."""

import pytest

from outreach import cli, demo
from outreach.models import Brief, SavedDraft
from outreach.store import (
    load_match,
    save_cv,
    save_draft,
    save_match,
    save_profile,
    save_research,
)

NAME = "Northwind Turbines"
RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
BRIEF = Brief(research=RESEARCH, match=MATCH, profile=demo.PROFILE_DATA, found=demo.FOUND)
EMAIL = demo.DemoWriter().write(BRIEF, None)
COMMANDS = [["research", demo.URL], ["match", NAME], ["write", NAME, "--found", demo.FOUND]]


class Paid(Exception):
    pass


@pytest.fixture(autouse=True)
def everything_is_saved(tmp_path, monkeypatch):
    (tmp_path / "cv.txt").write_text(demo.CV)
    save_cv(tmp_path / "cv.txt")
    save_profile(demo.PROFILE_DATA)
    save_research(RESEARCH)
    save_match(NAME, MATCH)
    save(passed=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up")

    def client():
        raise Paid

    monkeypatch.setattr(cli.anthropic, "Anthropic", client)


def save(passed):
    problems = [] if passed else ["Too strong."]
    save_draft(
        NAME,
        SavedDraft(email=EMAIL, passed=passed, problems=problems, warnings=[], evidence={}),
    )


@pytest.mark.parametrize("command", COMMANDS)
def test_a_saved_result_is_shown_without_calling_the_model(command, capsys):
    assert cli.main(command) == 0
    shown = capsys.readouterr().out
    assert "cost nothing" in shown
    assert NAME in shown


@pytest.mark.parametrize("command", COMMANDS)
def test_again_asks_for_a_new_result(command):
    with pytest.raises(Paid):
        cli.main([*command, "--again"])


def test_a_draft_that_failed_the_checks_can_be_written_again():
    save(passed=False)
    with pytest.raises(Paid):
        cli.main(COMMANDS[2])


@pytest.mark.parametrize(
    "url", ["http://www.northwind-turbines.example/", "northwind-turbines.example"]
)
def test_the_same_page_is_recognised(url, capsys):
    assert cli.main(["research", url]) == 0


def test_another_page_is_not_the_same_organisation():
    save_research(RESEARCH.model_copy(update={"url": demo.URL}))
    with pytest.raises(Paid):
        cli.main(["research", f"{demo.URL}/another-group"])


def test_an_older_file_is_found_by_its_site():
    # Its start page was not quoted, so only another page of the site is in the file.
    page = RESEARCH.sources[0].model_copy(update={"url": f"{demo.URL}/products"})
    save_research(RESEARCH.model_copy(update={"sources": [page]}))
    assert cli.main(["research", demo.URL]) == 0


def test_the_start_of_a_name_is_enough_if_it_is_clear(capsys):
    assert cli.main(["match", "northwind"]) == 0
    save_research(RESEARCH.model_copy(update={"organisation": "Northwind Solar"}))
    assert cli.main(["match", "northwind"]) == 1
    assert "Northwind Solar" in capsys.readouterr().err


def test_new_research_drops_the_old_match():
    save_research(RESEARCH)
    assert load_match(NAME) is None


@pytest.mark.parametrize("command", [["match"], ["show"], ["write", "--found", "x"]])
def test_an_unknown_name_shows_the_saved_ones(command, capsys):
    assert cli.main([command[0], "North", *command[1:]]) == 1
    assert NAME in capsys.readouterr().err
