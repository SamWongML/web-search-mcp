"""E2E tests for MCP HTTP tool calls with strict provider contracts."""

from __future__ import annotations

from typing import Any

from starlette.testclient import TestClient


def _load_fresh_app() -> tuple[Any, Any]:
    """Reload app/server modules to get a fresh MCP session manager."""
    import importlib

    import web_search_mcp.app
    import web_search_mcp.server

    importlib.reload(web_search_mcp.server)
    importlib.reload(web_search_mcp.app)
    return web_search_mcp.app.app, web_search_mcp.server


def _mcp_post(client: TestClient, payload: dict[str, Any], session_id: str | None = None):
    """Send a JSON-RPC request to MCP over HTTP."""
    headers = {
        "Accept": "application/json, text/event-stream",
        "Host": "localhost:8000",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    return client.post("/mcp", json=payload, headers=headers)


def _initialize_session(client: TestClient) -> str:
    """Initialize MCP and return session id."""
    response = _mcp_post(
        client,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1.0"},
            },
        },
    )
    assert response.status_code == 200
    assert response.json()["result"]["protocolVersion"] == "2024-11-05"

    session_id = response.headers.get("mcp-session-id")
    assert session_id
    return session_id


class _NoopScraper:
    async def close(self) -> None:
        return None


def test_web_search_uses_strict_ddgs_contract(monkeypatch):
    """Run full MCP HTTP flow and assert DDGS is called with stable signature."""

    class StrictDDGS:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        def text(
            self,
            query: str,
            *,
            region: str,
            safesearch: str,
            timelimit: str | None,
            max_results: int,
        ) -> list[dict[str, str]]:
            self.calls.append(
                {
                    "query": query,
                    "region": region,
                    "safesearch": safesearch,
                    "timelimit": timelimit,
                    "max_results": max_results,
                }
            )
            return [
                {
                    "title": "Python Docs",
                    "href": "https://docs.python.org/3/",
                    "body": "Official documentation for Python.",
                },
                {
                    "title": "Asyncio Docs",
                    "href": "https://docs.python.org/3/library/asyncio.html",
                    "body": "Asynchronous I/O in Python.",
                },
            ]

    app, server_module = _load_fresh_app()
    from web_search_mcp.providers.duckduckgo import DuckDuckGoProvider

    strict_ddgs = StrictDDGS()
    provider = DuckDuckGoProvider()
    monkeypatch.setattr(provider, "_create_ddgs", lambda: strict_ddgs)

    async def _create_scraper():
        return _NoopScraper()

    monkeypatch.setattr(server_module, "create_scraper", _create_scraper)
    monkeypatch.setattr(server_module, "create_providers", lambda _http_client: [provider])

    with TestClient(app, raise_server_exceptions=False) as client:
        session_id = _initialize_session(client)

        list_response = _mcp_post(
            client,
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            session_id=session_id,
        )
        assert list_response.status_code == 200
        tool_names = [tool["name"] for tool in list_response.json()["result"]["tools"]]
        assert "web_search" in tool_names

        call_response = _mcp_post(
            client,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "web_search",
                    "arguments": {
                        "query": "python asyncio",
                        "max_results": 2,
                        "region": "us-en",
                        "safe_search": False,
                        "time_range": "week",
                        "include_domains": ["docs.python.org"],
                        "exclude_domains": ["ads.python.org"],
                    },
                },
            },
            session_id=session_id,
        )

    assert call_response.status_code == 200
    tool_result = call_response.json()["result"]
    assert tool_result["isError"] is False

    structured = tool_result["structuredContent"]
    assert structured["provider"] == "duckduckgo"
    assert structured["total_results"] == 2
    assert len(strict_ddgs.calls) == 1
    assert strict_ddgs.calls[0]["region"] == "us-en"
    assert strict_ddgs.calls[0]["safesearch"] == "off"
    assert strict_ddgs.calls[0]["timelimit"] == "w"
    assert strict_ddgs.calls[0]["max_results"] == 2
    assert "site:docs.python.org" in strict_ddgs.calls[0]["query"]
    assert "-site:ads.python.org" in strict_ddgs.calls[0]["query"]


def test_web_search_reports_provider_errors(monkeypatch):
    """Run full MCP HTTP flow and verify provider failures surface as tool errors."""

    class FailingDDGS:
        def text(
            self,
            query: str,
            *,
            region: str,
            safesearch: str,
            timelimit: str | None,
            max_results: int,
        ) -> list[dict[str, str]]:
            # Keep the strict call contract while forcing a provider failure.
            _ = (query, region, safesearch, timelimit, max_results)
            raise RuntimeError("simulated ddgs failure")

    app, server_module = _load_fresh_app()
    from web_search_mcp.providers.duckduckgo import DuckDuckGoProvider

    provider = DuckDuckGoProvider()
    monkeypatch.setattr(provider, "_create_ddgs", lambda: FailingDDGS())

    async def _create_scraper():
        return _NoopScraper()

    monkeypatch.setattr(server_module, "create_scraper", _create_scraper)
    monkeypatch.setattr(server_module, "create_providers", lambda _http_client: [provider])

    with TestClient(app, raise_server_exceptions=False) as client:
        session_id = _initialize_session(client)
        call_response = _mcp_post(
            client,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "web_search",
                    "arguments": {"query": "python", "max_results": 1},
                },
            },
            session_id=session_id,
        )

    assert call_response.status_code == 200
    tool_result = call_response.json()["result"]
    assert tool_result["isError"] is True
    error_text = tool_result["content"][0]["text"]
    assert "duckduckgo" in error_text
    assert "simulated ddgs failure" in error_text
