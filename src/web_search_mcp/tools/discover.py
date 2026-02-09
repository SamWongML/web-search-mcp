"""URL discovery tool for MCP."""

from typing import TYPE_CHECKING, Any, cast

from mcp.server.fastmcp import Context, FastMCP

from web_search_mcp.models.scrape import DiscoverResult

if TYPE_CHECKING:
    from web_search_mcp.server import AppContext


def register(mcp: FastMCP) -> None:
    """Register the discover_urls tool with the MCP server."""

    @mcp.tool()
    async def discover_urls(
        url: str,
        max_urls: int = 100,
        ctx: Context[Any, Any, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Discover all URLs on a website starting from a base URL.

        Crawls a website and returns all discovered URLs. Useful for site mapping
        and finding content to scrape.

        Args:
            url: Base URL to start discovery (required)
            max_urls: Maximum number of URLs to discover (1-500, default: 100)

        Returns:
            List of discovered URLs with metadata
        """
        # Validate inputs
        max_urls = max(1, min(500, max_urls))

        if ctx is None:
            raise ValueError("Tool context is required")

        # Get app context
        app_ctx = cast("AppContext", ctx.request_context.lifespan_context)

        # Perform URL discovery
        result: DiscoverResult = await app_ctx.scraper.discover_urls(
            base_url=url,
            max_urls=max_urls,
        )

        return result.model_dump()
