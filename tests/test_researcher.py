import pytest
from fakes import FakeClient, turn
from pydantic import ValidationError

from outreach.agents import researcher as module
from outreach.agents.researcher import ClaudeResearcher, ResearchFailed
from outreach.guards.quotes import quote_problem, support_problem
from outreach.llm import MAX_OUTPUT, Budget, BudgetExceeded, Llm
from outreach.models import Claim, Research
from outreach.tools.fetch import Unreadable, make_source
from outreach.tools.papers import PaperSearch

HOME = "https://turbines.example/"
TEXT = "Northwind Turbines flags unusual gearbox temperatures before a turbine fails."
QUOTE = "flags unusual gearbox temperatures"
HOME_ID = make_source(HOME, TEXT).id

READ_HOME = ("read_page", {"url": HOME})
CLAIM = ("record_claim", {"text": "They find faults.", "source_id": HOME_ID, "quote": QUOTE})
FINISH = ("finish", {"organisation": "Northwind Turbines"})


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages
        self.opened = []

    def read(self, url, allowed):
        self.opened.append(url)
        if url not in self.pages:
            raise Unreadable(url, "HTTP 404")
        return self.pages[url]


def setup(turns, pages=None, budget=None, input_tokens=1_000, **options):
    client = FakeClient(turns, input_tokens)
    fetcher = FakeFetcher(pages or {HOME: make_source(HOME, TEXT)})
    agent = ClaudeResearcher(Llm(client, budget or Budget()), fetcher, **options)
    return agent, client, fetcher


def test_reads_records_and_finishes():
    agent, _, _ = setup([turn(READ_HOME), turn(CLAIM), turn(FINISH)])
    research = agent.research(HOME)
    assert research.organisation == "Northwind Turbines"
    assert [claim.quote for claim in research.claims] == [QUOTE]
    assert research.sources[0].url == HOME


def test_an_unreadable_page_is_reported_to_the_model_and_to_the_user():
    team = HOME + "team"
    pages = {HOME: make_source(HOME, TEXT, links=[team])}
    turns = [turn(READ_HOME), turn(("read_page", {"url": team})), turn(CLAIM, FINISH)]
    agent, client, _ = setup(turns, pages)
    assert agent.research(HOME).notes == [f"Could not read {team}: HTTP 404"]
    assert client.last_results() == [(True, f"Could not read {team}: HTTP 404")]


def test_a_start_page_that_cannot_be_read_costs_nothing():
    agent, client, _ = setup([], pages={HOME + "other": make_source(HOME, TEXT)})
    with pytest.raises(ResearchFailed, match="--text-file"):
        agent.research(HOME)
    assert client.requests == []


def test_no_page_is_opened_twice():
    team = HOME + "team"
    pages = {HOME: make_source(HOME, TEXT, links=[team])}
    read_team = ("read_page", {"url": team})
    agent, client, fetcher = setup(
        [turn(READ_HOME, read_team), turn(read_team), turn(CLAIM, FINISH)], pages
    )
    agent.research(HOME)
    assert fetcher.opened == [HOME, team]
    assert "will not help" in client.last_results()[0][1]


def test_a_malformed_address_does_not_stop_the_run():
    bad = ("read_page", {"url": "http://[bad"})
    agent, client, _ = setup([turn(bad), turn(READ_HOME), turn(CLAIM, FINISH)])
    agent.research(HOME)
    assert client.requests[1]["messages"][-1]["content"][0]["is_error"] is True


def test_nothing_quotable_is_a_failure_not_an_empty_result():
    agent, _, _ = setup([turn(READ_HOME), turn(FINISH)])
    with pytest.raises(ResearchFailed, match="nothing that can be quoted"):
        agent.research(HOME)


def test_text_the_user_pasted_is_used_instead_of_opening_the_page():
    pasted = make_source(HOME, TEXT, origin="pasted")
    agent, _, fetcher = setup([turn(READ_HOME), turn(CLAIM, FINISH)], pasted=lambda url: pasted)
    assert agent.research(HOME).sources == [pasted]
    assert fetcher.opened == []


def test_a_found_paper_can_be_quoted():
    paper = make_source("https://arxiv.example/1", TEXT)
    search = ("search_papers", {"query": "gearbox"})
    claim = ("record_claim", {"text": "A paper.", "source_id": paper.id, "quote": QUOTE})
    found = PaperSearch(papers=[paper], failures=["OpenAlex: HTTP 429"])
    agent, _, _ = setup([turn(search), turn(claim, FINISH)], papers=lambda query, limit: found)
    research = agent.research(HOME)
    assert research.sources == [paper]
    assert research.notes == ["Could not search OpenAlex: HTTP 429"]


@pytest.mark.parametrize("reason", ["max_tokens", "refusal"])
def test_tool_calls_of_an_interrupted_reply_are_not_run(reason):
    team = HOME + "team"
    pages = {url: make_source(url, TEXT, links=[team]) for url in (HOME, team)}
    read_team = ("read_page", {"url": team})
    agent, _, fetcher = setup([turn(read_team, stop_reason=reason)], pages)
    with pytest.raises(ResearchFailed, match=reason):
        agent.research(HOME)
    assert fetcher.opened == [HOME]


def test_a_model_that_never_finishes_is_stopped():
    turns = [turn(READ_HOME, CLAIM)] + [turn() for _ in range(99)]
    agent, client, _ = setup(turns)
    assert "turns used" in agent.research(HOME).notes[0]
    assert len(client.requests) == module.MAX_TURNS


# Budget cap. Mistake it prevents: a loop that quietly keeps spending.


def test_the_budget_stops_the_call_before_the_money_is_spent():
    client = FakeClient([turn()])
    with pytest.raises(BudgetExceeded):
        Llm(client, Budget(limit=0.10)).call("system", [])
    assert client.requests == []


def test_an_expensive_run_never_passes_its_limit():
    usage = {"input_tokens": 20_000, "output_tokens": MAX_OUTPUT}
    turns = [turn(READ_HOME, CLAIM, usage=usage)] + [turn(usage=usage) for _ in range(99)]
    budget = Budget(limit=1.50)
    agent, _, _ = setup(turns, budget=budget, input_tokens=20_000)
    assert "limit" in agent.research(HOME).notes[0]
    assert 0 < budget.spent <= 1.50 - module.RESERVE


def test_cached_tokens_are_priced_separately():
    budget = Budget()
    budget.record(
        turn(
            usage={
                "input_tokens": 1_000_000,
                "output_tokens": 1_000_000,
                "cache_creation_input_tokens": 1_000_000,
                "cache_read_input_tokens": 1_000_000,
            }
        ).usage
    )
    assert budget.spent == pytest.approx(4 + 20 + 5 + 0.20)


# Quote check. Mistake it prevents: a claim backed by words the source never said.


@pytest.mark.parametrize(
    ("quote", "problem"),
    [
        ("flags unusual gearbox temperatures", None),
        ("flags unusual\n  gearbox temperatures", None),
        ("flags unusual gearbox vibrations", "word for word"),
        ("a turbine", "shorter"),
    ],
)
def test_quote_check(quote, problem):
    result = quote_problem(quote, TEXT)
    assert result is None if problem is None else problem in result


@pytest.mark.parametrize(
    ("statement", "missing"),
    [
        ("The error was 0.29%.", None),
        ("They support more than 10 makers.", None),
        ("The error was 0.92%.", "0.92"),
        ("It happened on an N163 turbine.", "N163"),
    ],
)
def test_a_number_in_a_claim_must_be_in_its_quote(statement, missing):
    problem = support_problem(statement, "Only a 0.29% difference, across 10+ turbine makers.")
    assert problem is None if missing is None else missing in problem


@pytest.mark.parametrize(
    "quote",
    [
        ", capable of predicting the temperature",
        "based on data such as:",
        "a controlled masking ablation showed the",
    ],
)
def test_a_quote_cut_off_in_the_middle_is_refused(quote):
    assert "cut off" in support_problem("They predict temperature.", quote)


def test_a_claim_with_an_unsupported_number_is_sent_back():
    wrong = ("record_claim", {**CLAIM[1], "text": "They cut faults by 33%."})
    agent, client, _ = setup([turn(READ_HOME), turn(wrong), turn(CLAIM, FINISH)])
    assert len(agent.research(HOME).claims) == 1
    assert client.last_results() == [(True, "Not saved: the quote does not contain 33.")]


def test_an_invented_quote_is_sent_back_and_the_corrected_one_is_kept():
    invented = ("record_claim", {**CLAIM[1], "quote": "the world leader in gearbox monitoring"})
    agent, client, _ = setup([turn(READ_HOME), turn(invented), turn(CLAIM, FINISH)])
    assert [claim.quote for claim in agent.research(HOME).claims] == [QUOTE]
    is_error, message = client.last_results()[0]
    assert is_error and "word for word" in message


def test_no_agent_can_hand_over_an_invented_quote():
    claim = Claim(id="c1", text="Leader.", source_id=HOME_ID, quote="the world leader in gearboxes")
    with pytest.raises(ValidationError, match="word for word"):
        Research(organisation="X", sources=[make_source(HOME, TEXT)], claims=[claim])
