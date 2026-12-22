"""Find recent papers through three public APIs.

Each paper becomes a Source whose text is its title, authors and abstract, so a quote from a
paper is checked the same way as a quote from a web page. If one API fails, the others still answer
and the failure is reported.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date

import httpx

from outreach.models import Source
from outreach.tools.fetch import USER_AGENT, make_source

ATOM = "{http://www.w3.org/2005/Atom}"
RECENT_YEARS = 3


@dataclass
class PaperSearch:
    papers: list[Source] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)


def search_papers(query: str, limit: int = 5, client: httpx.Client | None = None) -> PaperSearch:
    client = client or httpx.Client(timeout=20)
    result = PaperSearch()
    seen: set[str] = set()
    for name, search in (
        ("arXiv", _arxiv),
        ("OpenAlex", _openalex),
        ("Semantic Scholar", _semantic_scholar),
    ):
        try:
            found = search(client, query, limit)
        except httpx.HTTPStatusError as error:
            result.failures.append(f"{name}: HTTP {error.response.status_code}")
            continue
        except (httpx.HTTPError, ET.ParseError, ValueError, KeyError, TypeError) as error:
            result.failures.append(f"{name}: {type(error).__name__}")
            continue
        for title, authors, abstract, url in found:
            key = re.sub(r"\W+", "", title).lower()
            # Without an abstract there is nothing to quote.
            if abstract and url and key not in seen:
                seen.add(key)
                result.papers.append(make_source(url, f"{title}\nAuthors: {authors}\n\n{abstract}"))
    return result


Found = list[tuple[str, str, str, str]]  # title, authors, abstract, url


def _first_year() -> int:
    return date.today().year - RECENT_YEARS


def _get(client: httpx.Client, url: str, params: dict, headers: dict | None = None):
    response = client.get(url, params=params, headers={"User-Agent": USER_AGENT, **(headers or {})})
    response.raise_for_status()
    return response


def _arxiv(client: httpx.Client, query: str, limit: int) -> Found:
    # arXiv allows one request every three seconds. A search sends exactly one.
    words = " AND ".join(f"all:{word}" for word in re.findall(r"\w+", query))
    params = {"search_query": words, "max_results": limit, "sortBy": "submittedDate"}
    root = ET.fromstring(_get(client, "https://export.arxiv.org/api/query", params).content)
    return [
        (
            _tidy(entry.findtext(ATOM + "title", "")),
            ", ".join(_tidy(name.text or "") for name in entry.iter(ATOM + "name")),
            _tidy(entry.findtext(ATOM + "summary", "")),
            _tidy(entry.findtext(ATOM + "id", "")),
        )
        for entry in root.iter(ATOM + "entry")
    ]


def _tidy(text: str) -> str:
    return " ".join(text.split())


def _openalex(client: httpx.Client, query: str, limit: int) -> Found:
    key = os.environ.get("OPENALEX_API_KEY")
    params = {
        "search": query,
        # Sorted by relevance, OpenAlex puts much-cited old papers first.
        "filter": f"publication_year:>{_first_year() - 1}",
        "per_page": limit,
        "select": "id,doi,title,authorships,abstract_inverted_index",
    }
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    works = _get(client, "https://api.openalex.org/works", params, headers).json()["results"]
    return [
        (
            work["title"] or "",
            ", ".join(_author(authorship) for authorship in work.get("authorships") or []),
            _abstract(work.get("abstract_inverted_index") or {}),
            work.get("doi") or work["id"],
        )
        for work in works
    ]


def _author(authorship: dict) -> str:
    places = ", ".join(place["display_name"] for place in authorship.get("institutions") or [])
    return authorship["author"]["display_name"] + (f" ({places})" if places else "")


def _abstract(index: dict[str, list[int]]) -> str:
    """OpenAlex stores an abstract as word -> positions. Put the words back in order."""
    positions = sorted((position, word) for word, places in index.items() for position in places)
    return " ".join(word for _, word in positions)


def _semantic_scholar(client: httpx.Client, query: str, limit: int) -> Found:
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    if not key:  # the limit shared by everyone without a key is usually used up
        return []
    params = {
        "query": query,
        "limit": limit,
        "fields": "title,authors,abstract,url",
        "year": f"{_first_year()}-",
    }
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    papers = _get(client, url, params, {"x-api-key": key}).json().get("data", [])
    return [
        (
            paper["title"] or "",
            ", ".join(author["name"] for author in paper.get("authors") or []),
            paper.get("abstract") or "",
            paper.get("url") or "",
        )
        for paper in papers
    ]
