"""Web search (DuckDuckGo HTML) and robots.txt-respecting page fetcher."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from maxse import __version__
from maxse.core.cancel import CancelToken
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import Tool

USER_AGENT = f"Maxse/{__version__} (personal assistant; respects robots.txt)"
DDG_SEARCH_URL = "https://html.duckduckgo.com/html/"
MAX_RESULTS = 8
MAX_DOWNLOAD_BYTES = 2_000_000
MAX_TEXT_CHARS = 20_000
FETCH_TIMEOUT = 15.0

_SKIP_TAGS: frozenset[str] = frozenset({"script", "style", "noscript", "template"})
_BLOCK_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "td",
        "th",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "header",
        "footer",
        "blockquote",
        "pre",
    }
)


class _VisibleTextParser(HTMLParser):
    def reset(self) -> None:
        super().reset()
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in _SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
        elif self._skip_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        raw = "".join(self._parts)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        cleaned = "\n".join(line for line in lines if line)
        return cleaned[:MAX_TEXT_CHARS]


def readable_text(html: str) -> str:
    """Extract visible text from HTML, dropping scripts and styles."""
    parser = _VisibleTextParser()
    parser.feed(html)
    parser.close()
    return parser.text()


def _unwrap_ddg_url(href: str) -> str:
    if href.startswith("//"):
        href = f"https:{href}"
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        uddg = qs.get("uddg")
        if uddg:
            return unquote(uddg[0])
    return href


class _DuckDuckGoParser(HTMLParser):
    def reset(self) -> None:
        super().reset()
        self.results: list[tuple[str, str, str]] = []
        self._in_title = False
        self._in_snippet = False
        self._snippet_depth = 0
        self._cur_url = ""
        self._title_parts: list[str] = []
        self._snippet_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._flush_current()
            self._in_title = True
            self._cur_url = _unwrap_ddg_url(attr_map.get("href") or "")
            self._title_parts = []
            self._snippet_parts = []
        elif "result__snippet" in classes:
            self._in_snippet = True
            self._snippet_depth = 1
        elif self._in_snippet:
            self._snippet_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if self._in_title and tag == "a":
            self._in_title = False
        elif self._in_snippet:
            self._snippet_depth -= 1
            if self._snippet_depth <= 0:
                self._in_snippet = False
                self._flush_current()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        elif self._in_snippet:
            self._snippet_parts.append(data)

    def _flush_current(self) -> None:
        title = " ".join("".join(self._title_parts).split())
        snippet = " ".join("".join(self._snippet_parts).split())
        if title and self._cur_url:
            self.results.append((title, self._cur_url, snippet))
        self._cur_url = ""
        self._title_parts = []
        self._snippet_parts = []

    def finish(self) -> list[tuple[str, str, str]]:
        self._flush_current()
        return self.results[:MAX_RESULTS]


def _check_http_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ToolDenied("only http and https web addresses can be used")
    return cleaned


def _robots_allows(client: httpx.Client, url: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"https://{parsed.netloc}/robots.txt"
    try:
        resp = client.get(robots_url, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    except httpx.TransportError:
        return False

    if resp.status_code in (401, 403):
        return False
    if 400 <= resp.status_code < 600:
        return True

    rp = RobotFileParser()
    rp.parse(resp.text.splitlines())
    return rp.can_fetch("Maxse", url)


def web_tools(client: httpx.Client | None = None) -> list[Tool]:
    """Create web_search and fetch_page tools."""

    def _with_client(fn: Any) -> Any:
        if client is not None:
            return fn(client)
        with httpx.Client(timeout=FETCH_TIMEOUT) as local_client:
            return fn(local_client)

    def web_search(args: dict[str, Any], _cancel: CancelToken) -> str:
        query = str(args["query"]).strip()
        if not query:
            return "error: query must not be empty"

        def _do(c: httpx.Client) -> str:
            try:
                resp = c.get(
                    DDG_SEARCH_URL,
                    params={"q": query},
                    headers={"User-Agent": USER_AGENT},
                    follow_redirects=True,
                )
            except httpx.TransportError:
                return "error: could not reach the search service"
            if resp.status_code >= 400:
                return f"error: search service returned HTTP {resp.status_code}"

            parser = _DuckDuckGoParser()
            parser.feed(resp.text)
            parser.close()
            hits = parser.finish()
            if not hits:
                return "no results"
            lines = [
                f"{idx}. {title} / {url} / {snippet}" if snippet else f"{idx}. {title} / {url}"
                for idx, (title, url, snippet) in enumerate(hits, start=1)
            ]
            return "\n".join(lines)

        return str(_with_client(_do))

    def fetch_page(args: dict[str, Any], _cancel: CancelToken) -> str:
        url = _check_http_url(str(args["url"]))

        def _do(c: httpx.Client) -> str:
            if not _robots_allows(c, url):
                return (
                    "error: robots.txt does not allow reading that page, or it could not be checked"
                )
            try:
                with c.stream(
                    "GET",
                    url,
                    headers={"User-Agent": USER_AGENT},
                    follow_redirects=True,
                ) as resp:
                    if resp.status_code >= 400:
                        return f"error: website returned HTTP {resp.status_code}"
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        remaining = MAX_DOWNLOAD_BYTES - total
                        if remaining <= 0:
                            break
                        piece = chunk[:remaining]
                        chunks.append(piece)
                        total += len(piece)
                    body = b"".join(chunks).decode("utf-8", errors="replace")
                    content_type = resp.headers.get("content-type", "").lower()
            except httpx.TransportError:
                return "error: could not reach that website"

            if "text/plain" in content_type:
                return body[:MAX_TEXT_CHARS]
            return readable_text(body)

        return str(_with_client(_do))

    return [
        Tool(
            name="web_search",
            description="Search the web using DuckDuckGo.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
            risk="external",
            handler=web_search,
        ),
        Tool(
            name="fetch_page",
            description=(
                "Fetch readable text from an http/https web page after checking robots.txt."
            ),
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
                "additionalProperties": False,
            },
            risk="external",
            handler=fetch_page,
        ),
    ]
