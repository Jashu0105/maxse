"""Tests for DuckDuckGo web search and robots.txt-respecting page fetch."""

from __future__ import annotations

import httpx

from maxse import __version__
from maxse.core.cancel import CancelToken
from maxse.tools.registry import ToolRegistry
from maxse.tools.web import USER_AGENT, readable_text, web_tools


def test_search_unwraps_url_shows_snippet_and_handles_no_hits() -> None:
    html = """
    <html><body>
      <div class="result">
        <a class="result__a"
           href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fdocs">Example Docs</a>
        <a class="result__snippet">Read the <b>official</b> docs here.</a>
      </div>
    </body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if "empty" in str(request.url):
            return httpx.Response(200, text="<html><body>No results</body></html>")
        return httpx.Response(200, text=html)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    reg = ToolRegistry()
    for t in web_tools(client=client):
        reg.register(t)

    search = reg.get("web_search")
    fetch = reg.get("fetch_page")
    assert search is not None and search.risk == "external"
    assert fetch is not None and fetch.risk == "external"

    out = reg.run(search, {"query": "example"}, CancelToken())
    assert "https://example.org/docs" in out
    assert "Read the official docs here." in out

    assert reg.run(search, {"query": "empty"}, CancelToken()) == "no results"


def test_fetch_checks_scheme_robots_drops_scripts_and_reports_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "blocked.test":
            return httpx.Response(200, text="User-agent: *\nDisallow: /secret\n")
        if request.url.host == "restricted.test":
            return httpx.Response(403, text="Forbidden")
        if request.url.host == "down.test":
            raise httpx.ConnectError("unreachable", request=request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404, text="not found")
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=(
                "<html><head><style>.x{}</style><script>evil()</script></head>"
                "<body><p>Hello world</p><noscript>nojs</noscript></body></html>"
            ),
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    reg = ToolRegistry()
    for t in web_tools(client=client):
        reg.register(t)
    fetch = reg.get("fetch_page")
    assert fetch is not None

    assert reg.run(fetch, {"url": "file:///etc/passwd"}, CancelToken()).startswith("denied:")
    assert "robots.txt" in reg.run(fetch, {"url": "https://blocked.test/secret"}, CancelToken())
    assert "robots.txt" in reg.run(fetch, {"url": "https://restricted.test/page"}, CancelToken())
    assert "robots.txt" in reg.run(fetch, {"url": "https://down.test/page"}, CancelToken())

    page = reg.run(fetch, {"url": "https://ok.test/page"}, CancelToken())
    assert "Hello world" in page
    assert "evil" not in page
    assert "nojs" not in page


def test_readable_text_keeps_visible_words_only() -> None:
    text = readable_text("<div><h1>Title</h1><script>var x=1;</script><p>Body text</p></div>")
    assert "Title" in text
    assert "Body text" in text
    assert "var x=1" not in text


def test_user_agent_includes_package_version() -> None:
    assert __version__ in USER_AGENT
    expected = f"Maxse/{__version__} (personal assistant; respects robots.txt)"
    assert expected == USER_AGENT

    seen_ua: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_ua.append(request.headers.get("user-agent", ""))
        return httpx.Response(200, text="<html><body>No results</body></html>")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    reg = ToolRegistry()
    for t in web_tools(client=client):
        reg.register(t)
    search = reg.get("web_search")
    assert search is not None
    reg.run(search, {"query": "test"}, CancelToken())
    assert seen_ua == [USER_AGENT]
