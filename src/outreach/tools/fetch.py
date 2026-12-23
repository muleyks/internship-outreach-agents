"""Read one web page politely, or say why it could not be read.

There is no fallback that guesses. A page is either returned as it was read or reported as
Unreadable, so an agent never works from an error page or a CAPTCHA screen.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from protego import Protego

from outreach.models import Source

USER_AGENT = "internship-outreach-agents/0.1"
MAX_BYTES = 10_000_000  # some site builders put images into the page itself
MAX_REDIRECTS = 5
MIN_DELAY = 1.0
MAX_DELAY = 30.0

# Below these lengths a page is a shell, a login form or a challenge, not an article.
MIN_TEXT = 200
MAX_WALL_TEXT = 1_500

CHALLENGE = re.compile(
    r"just a moment|attention required|verify (?:that )?you are (?:a )?human|"
    r"checking your browser|unusual traffic|are you a robot",
    re.IGNORECASE,
)
CAPTCHA_WIDGET = re.compile(r"g-recaptcha|h-captcha|cf-turnstile|cf-challenge", re.IGNORECASE)
HIDDEN_STYLE = re.compile(r"display:none|visibility:hidden|font-size:0(?![.\d])|opacity:0(?![.\d])")


class Unreadable(Exception):
    """The page could not be read. The message is shown to the user as it is."""

    def __init__(self, url: str, reason: str):
        super().__init__(f"Could not read {url}: {reason}")
        self.url = url
        self.reason = reason


class Fetcher:
    def __init__(
        self,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._client = client or httpx.Client(timeout=20)
        self._sleep = sleep
        self._clock = clock
        self._robots: dict[str, Protego | str] = {}
        self._last_request: dict[str, float] = {}

    def read(self, url: str, allowed: Callable[[str], bool] = lambda url: True) -> Source:
        current = url
        for _ in range(1 + MAX_REDIRECTS):
            if not allowed(current):
                raise Unreadable(url, f"it leads to another site ({urlsplit(current).hostname})")
            # Every hop is checked, so a redirect cannot lead to a page robots.txt forbids.
            self._check_robots(current)
            status, headers, body = self._get(current)
            if status in (301, 302, 303, 307, 308) and "location" in headers:
                current = urljoin(current, headers["location"])
                continue
            return _to_source(current, status, headers, body)
        raise Unreadable(url, "too many redirects")

    def _check_robots(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise Unreadable(url, "not a web address")
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        rules = self._robots[origin]
        if isinstance(rules, str):
            raise Unreadable(url, rules)
        if not rules.can_fetch(url, USER_AGENT):
            raise Unreadable(url, "robots.txt does not allow it")

    def _load_robots(self, origin: str) -> Protego | str:
        """Follow RFC 9309: no file means allowed, a server error means not allowed."""
        url = origin + "/robots.txt"
        for _ in range(1 + MAX_REDIRECTS):
            try:
                status, headers, body = self._get(url)
            except Unreadable as error:
                return f"robots.txt could not be checked ({error.reason})"
            if status in (301, 302, 303, 307, 308) and "location" in headers:
                url = urljoin(url, headers["location"])
                continue
            if status == 200:
                return Protego.parse(body.decode("utf-8", errors="replace"))
            if 400 <= status < 500 and status != 429:
                return Protego.parse("")
            return f"robots.txt could not be checked (HTTP {status})"
        return "robots.txt could not be checked (too many redirects)"

    def _get(self, url: str) -> tuple[int, httpx.Headers, bytes]:
        self._wait_turn(url)
        try:
            with self._client.stream(
                "GET", url, headers={"User-Agent": USER_AGENT}, follow_redirects=False
            ) as response:
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise Unreadable(url, "the page is too large")
                return response.status_code, response.headers, bytes(body)
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise Unreadable(url, f"connection failed ({type(error).__name__})") from error

    def _wait_turn(self, url: str) -> None:
        parts = urlsplit(url)
        host = parts.netloc
        rules = self._robots.get(f"{parts.scheme}://{host}")
        delay = MIN_DELAY
        if isinstance(rules, Protego):
            delay = max(delay, rules.crawl_delay(USER_AGENT) or 0)
        if delay > MAX_DELAY:
            raise Unreadable(url, f"the site asks for {delay:.0f} seconds between requests")
        if host in self._last_request:
            remaining = self._last_request[host] + delay - self._clock()
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()


def pasted_source(url: str, text: str) -> Source:
    """A page the user read and pasted, for sites this tool cannot read."""
    if not text.strip():
        raise Unreadable(url, "the pasted text is empty")
    return make_source(url, text.strip(), origin="pasted")


def source_id(url: str) -> str:
    return "s" + hashlib.sha256(url.encode()).hexdigest()[:8]


def make_source(
    url: str, text: str, origin: str = "fetched", links: list[str] | None = None
) -> Source:
    return Source(
        id=source_id(url),
        url=url,
        fetched_at=datetime.now(UTC),
        text=text,
        origin=origin,
        links=links or [],
    )


def _to_source(url: str, status: int, headers: httpx.Headers, body: bytes) -> Source:
    if status in (401, 403):
        raise Unreadable(url, f"access denied (HTTP {status})")
    if status != 200:
        raise Unreadable(url, f"HTTP {status}")
    kind = headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
        raise Unreadable(url, f"unsupported content type ({kind or 'none'})")
    links: list[str] = []
    if kind == "text/plain":
        text = body.decode("utf-8", errors="replace").strip()
    else:
        soup = BeautifulSoup(body, "html.parser")
        # Look for walls first: visible_text removes the forms and scripts that reveal them.
        asks_password = soup.select_one("input[type=password]") is not None
        has_captcha = CAPTCHA_WIDGET.search(str(soup)) is not None
        text = visible_text(soup)
        links = _links(soup, url)  # after visible_text, so hidden links are gone too
        if len(text) < MAX_WALL_TEXT:
            if has_captcha or CHALLENGE.search(text):
                raise Unreadable(url, "the site shows a CAPTCHA or bot check")
            if asks_password:
                raise Unreadable(url, "the page is behind a login")
    if len(text) < MIN_TEXT:
        raise Unreadable(url, "almost no text on the page, it may need JavaScript")
    return make_source(url, text, links=links)


def _links(soup: BeautifulSoup, base: str) -> list[str]:
    found: dict[str, None] = {}  # a dict keeps the order and drops duplicates
    for tag in soup.find_all("a", href=True):
        try:
            link = urldefrag(urljoin(base, tag["href"])).url
        except ValueError:  # a malformed address on the page
            continue
        if link.startswith(("http://", "https://")):
            found[link] = None
    return list(found)


def visible_text(soup: BeautifulSoup) -> str:
    """The text a visitor would see.

    Text hidden from people is a common place for instructions aimed at AI tools, so it is removed.
    Text hidden through a stylesheet is not detected.
    """
    for tag in soup(["script", "style", "noscript", "template", "svg", "head"]):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        style = str(tag.get("style", "")).replace(" ", "").lower()
        if tag.has_attr("hidden") or tag.get("aria-hidden") == "true" or HIDDEN_STYLE.search(style):
            tag.decompose()
    for tag in soup.select('a[href^="mailto:"]'):
        address = unquote(tag["href"][len("mailto:") :].split("?")[0])
        if address and address not in tag.get_text():
            tag.append(f" ({address})")  # published, but only as the target of the link
    lines = (" ".join(line.split()) for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)
