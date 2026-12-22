from datetime import date

import httpx
import pytest

from outreach.tools.papers import RECENT_YEARS, search_papers

ARXIV = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/1234.5678</id><title>Wind Ramp
  Forecasting</title><author><name>Ada Example</name></author>
<summary>We predict ramps.</summary></entry></feed>"""
OPENALEX = {
    "results": [
        {
            "id": "https://openalex.org/W1",
            "doi": None,
            "title": "Solar Nowcasting",
            "authorships": [
                {
                    "author": {"display_name": "Bo Sample"},
                    "institutions": [{"display_name": "Example University"}],
                }
            ],
            "abstract_inverted_index": {"clouds": [1, 3], "Tracking": [0], "over": [2]},
        },
        {"id": "https://openalex.org/W2", "doi": None, "title": "No Abstract"},
    ]
}
SCHOLAR = {
    "data": [
        {"title": "Wind ramp forecasting", "abstract": "Same paper.", "url": "https://s2.example/1"}
    ]
}


@pytest.fixture(autouse=True)
def scholar_key(monkeypatch):
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "made-up")


def client(**overrides):
    answers = {
        "export.arxiv.org": httpx.Response(200, text=ARXIV),
        "api.openalex.org": httpx.Response(200, json=OPENALEX),
        "api.semanticscholar.org": httpx.Response(200, json=SCHOLAR),
    }
    answers.update({host.replace("_", "."): answer for host, answer in overrides.items()})
    return httpx.Client(transport=httpx.MockTransport(lambda request: answers[request.url.host]))


def test_merges_results_without_duplicates_or_papers_that_have_no_abstract():
    result = search_papers("wind ramp", client=client())
    assert [paper.text for paper in result.papers] == [
        "Wind Ramp Forecasting\nAuthors: Ada Example\n\nWe predict ramps.",
        "Solar Nowcasting\nAuthors: Bo Sample (Example University)\n\nTracking clouds over clouds",
    ]
    assert result.failures == []


def test_one_failing_api_is_reported_and_the_others_still_answer():
    result = search_papers("wind", client=client(api_openalex_org=httpx.Response(429)))
    assert len(result.papers) == 1
    assert result.failures == ["OpenAlex: HTTP 429"]


def test_only_recent_papers_are_requested():
    requests = {}

    def respond(request):
        requests[request.url.host] = request.url.params
        return httpx.Response(429)

    search_papers("wind", client=httpx.Client(transport=httpx.MockTransport(respond)))
    first_year = date.today().year - RECENT_YEARS
    assert requests["api.openalex.org"]["filter"] == f"publication_year:>{first_year - 1}"
    assert requests["api.semanticscholar.org"]["year"] == f"{first_year}-"
    assert requests["export.arxiv.org"]["sortBy"] == "submittedDate"


def test_semantic_scholar_is_left_out_without_a_key(monkeypatch):
    monkeypatch.delenv("SEMANTIC_SCHOLAR_API_KEY")
    result = search_papers("wind", client=client(api_semanticscholar_org=httpx.Response(429)))
    assert len(result.papers) == 2
    assert result.failures == []
