"""Crawl4AI-based web scraper (browser-based, handles JavaScript)."""

import time
from collections.abc import AsyncIterable
from typing import Any

import structlog

from web_search_mcp.exceptions import ScraperContentError
from web_search_mcp.models.common import Image, Link, Metadata
from web_search_mcp.models.scrape import DiscoverResult, ScrapeOptions, ScrapeResult
from web_search_mcp.utils.content_extractor import extract_main_content
from web_search_mcp.utils.markdown import (
    clean_markdown,
    markdown_to_text,
    truncate_markdown,
    truncate_text,
)

logger = structlog.get_logger(__name__)


class Crawl4AIScraper:
    """
    Crawl4AI-based web scraper.

    A high-performance browser-based scraper that handles JavaScript-heavy sites.
    Provides LLM-optimized markdown output.

    https://github.com/unclecode/crawl4ai
    """

    def __init__(
        self,
        timeout_seconds: int = 30,
        max_concurrent: int = 5,
        headless: bool = True,
    ) -> None:
        """
        Initialize the Crawl4AI scraper.

        Args:
            timeout_seconds: Page load timeout
            max_concurrent: Maximum concurrent browser sessions
            headless: Run browser in headless mode
        """
        self._timeout = timeout_seconds
        self._max_concurrent = max_concurrent
        self._headless = headless
        self._crawler = None
        self._initialized = False

    @property
    def name(self) -> str:
        """Return the scraper name."""
        return "crawl4ai"

    async def _ensure_initialized(self) -> None:
        """Ensure the crawler is initialized."""
        if self._initialized:
            return

        try:
            from crawl4ai import AsyncWebCrawler, BrowserConfig

            browser_config = BrowserConfig(
                headless=self._headless,
                browser_type="chromium",
                verbose=False,
            )

            self._crawler = AsyncWebCrawler(config=browser_config)
            if self._crawler:
                await self._crawler.__aenter__()
            self._initialized = True

            logger.info("crawl4ai_initialized", headless=self._headless)

        except ImportError as e:
            logger.error("crawl4ai_import_error", error=str(e))
            raise
        except Exception as e:
            logger.error("crawl4ai_init_error", error=str(e))
            raise

    @staticmethod
    def _normalize_formats(formats: list[Any] | None) -> set[str]:
        if not formats:
            return {"markdown"}
        return {f.strip().lower() for f in formats if f and f.strip()}

    def _build_content(
        self,
        html: str,
        url: str,
        options: ScrapeOptions,
        fallback_markdown: str | None = None,
    ) -> tuple[str, str | None, str | None]:
        formats = self._normalize_formats(options.formats)
        want_markdown = "markdown" in formats
        want_text = "text" in formats
        want_html = "html" in formats

        markdown = ""
        text: str | None = None
        html_out: str | None = None

        if want_markdown:
            markdown = extract_main_content(
                html,
                url=url,
                include_links=options.include_links,
                include_images=options.include_images,
                include_tables=True,
                favor_precision=True,
                only_main_content=bool(options.only_main_content),
                include_selectors=options.include_tags,
                exclude_selectors=options.exclude_tags,
                output_format="markdown",
            )

            if (not markdown or len(markdown.strip()) < 50) and fallback_markdown:
                markdown = clean_markdown(fallback_markdown)

        if want_text:
            if markdown:
                text = markdown_to_text(markdown)
            else:
                text = extract_main_content(
                    html,
                    url=url,
                    include_links=options.include_links,
                    include_images=options.include_images,
                    include_tables=True,
                    favor_precision=True,
                    only_main_content=bool(options.only_main_content),
                    include_selectors=options.include_tags,
                    exclude_selectors=options.exclude_tags,
                    output_format="text",
                )

            if (not text or len(text.strip()) < 50) and fallback_markdown:
                text = markdown_to_text(clean_markdown(fallback_markdown))

        if want_html:
            html_out = extract_main_content(
                html,
                url=url,
                include_links=options.include_links,
                include_images=options.include_images,
                include_tables=True,
                favor_precision=True,
                only_main_content=bool(options.only_main_content),
                include_selectors=options.include_tags,
                exclude_selectors=options.exclude_tags,
                output_format="html",
            )

        if options.max_length:
            if markdown:
                markdown = truncate_markdown(markdown, options.max_length)
            if text:
                text = truncate_text(text, options.max_length)

        return markdown, text, html_out

    async def scrape(
        self,
        url: str,
        options: ScrapeOptions | None = None,
    ) -> ScrapeResult:
        """
        Scrape a single URL using Crawl4AI.

        Args:
            url: URL to scrape
            options: Scraping options

        Returns:
            ScrapeResult with markdown content
        """
        options = (options or ScrapeOptions()).apply_defaults()
        start_time = time.monotonic()

        try:
            await self._ensure_initialized()

            from crawl4ai import CacheMode, CrawlerRunConfig

            run_config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                page_timeout=self._timeout * 1000,  # Convert to ms
                wait_until="domcontentloaded",
                word_count_threshold=10,
            )

            # Add wait for selector if specified
            if options.wait_for_selector:
                run_config = CrawlerRunConfig(
                    cache_mode=CacheMode.BYPASS,
                    page_timeout=self._timeout * 1000,
                    wait_until="domcontentloaded",
                    wait_for=options.wait_for_selector,
                )

            if not self._crawler:
                raise ScraperContentError(url, "Crawler not initialized")

            result = await self._crawler.arun(url=url, config=run_config)

            elapsed_ms = (time.monotonic() - start_time) * 1000

            if not result.success:
                return ScrapeResult.from_error(
                    url, result.error_message or "Crawl failed", elapsed_ms
                )

            fallback_markdown = None
            if hasattr(result, "markdown"):
                if hasattr(result.markdown, "raw_markdown"):
                    fallback_markdown = result.markdown.raw_markdown
                elif hasattr(result.markdown, "fit_markdown"):
                    fallback_markdown = result.markdown.fit_markdown
                else:
                    fallback_markdown = str(result.markdown)

            formats = self._normalize_formats(options.formats)
            markdown, text, html_out = self._build_content(
                result.html,
                url,
                options,
                fallback_markdown=fallback_markdown,
            )

            # Build metadata
            metadata = Metadata()
            if options.include_metadata and hasattr(result, "metadata") and result.metadata:
                metadata = Metadata(
                    title=result.metadata.get("title"),
                    description=result.metadata.get("description"),
                    author=result.metadata.get("author"),
                    language=result.metadata.get("language"),
                )

            # Extract links if requested
            links: list[Link] = []
            if options.include_links and hasattr(result, "links"):
                internal = (
                    result.links.get("internal", []) if isinstance(result.links, dict) else []
                )
                external = (
                    result.links.get("external", []) if isinstance(result.links, dict) else []
                )

                for link_data in internal + external:
                    if isinstance(link_data, dict):
                        links.append(
                            Link(
                                url=link_data.get("href", ""),
                                text=link_data.get("text"),
                            )
                        )
                    elif isinstance(link_data, str):
                        links.append(Link(url=link_data))

            # Extract images if requested
            images: list[Image] = []
            if options.include_images and hasattr(result, "media"):
                media_images = (
                    result.media.get("images", []) if isinstance(result.media, dict) else []
                )
                for img_data in media_images:
                    if isinstance(img_data, dict):
                        images.append(
                            Image(
                                url=img_data.get("src", ""),
                                alt=img_data.get("alt"),
                            )
                        )

            raw_html = result.html if "raw_html" in formats else None

            return ScrapeResult(
                url=url,
                markdown=markdown,
                text=text,
                html=html_out,
                raw_html=raw_html,
                metadata=metadata,
                links=links[:100],
                images=images[:50],
                scrape_time_ms=elapsed_ms,
                success=True,
            )

        except Exception as e:
            elapsed_ms = (time.monotonic() - start_time) * 1000
            logger.exception("crawl4ai_scrape_error", url=url, error=str(e))
            return ScrapeResult.from_error(url, str(e), elapsed_ms)

    async def scrape_batch(
        self,
        urls: list[str],
        options: ScrapeOptions | None = None,
        max_concurrent: int = 5,
    ) -> list[ScrapeResult]:
        """
        Scrape multiple URLs concurrently using Crawl4AI.

        Args:
            urls: List of URLs to scrape
            options: Scraping options
            max_concurrent: Maximum concurrent scrapes

        Returns:
            List of ScrapeResult objects
        """
        options = (options or ScrapeOptions()).apply_defaults()
        start_time = time.monotonic()

        try:
            await self._ensure_initialized()

            from crawl4ai import CacheMode, CrawlerRunConfig, MemoryAdaptiveDispatcher

            run_config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                page_timeout=self._timeout * 1000,
                wait_until="domcontentloaded",
            )

            dispatcher = MemoryAdaptiveDispatcher(
                max_session_permit=max_concurrent,
                memory_threshold_percent=80.0,
                check_interval=1.0,
            )

            if not self._crawler:
                raise ScraperContentError("batch", "Crawler not initialized")

            raw_results = await self._crawler.arun_many(
                urls=urls,
                config=run_config,
                dispatcher=dispatcher,
            )

            if isinstance(raw_results, AsyncIterable):
                materialized_results = [item async for item in raw_results]
            else:
                materialized_results = list(raw_results)

            formats = self._normalize_formats(options.formats)

            # Convert to ScrapeResult objects
            results: list[ScrapeResult] = []
            for raw_result in materialized_results:
                elapsed_ms = (time.monotonic() - start_time) * 1000

                if not raw_result.success:
                    results.append(
                        ScrapeResult.from_error(
                            raw_result.url,
                            raw_result.error_message or "Crawl failed",
                            elapsed_ms,
                        )
                    )
                    continue

                fallback_markdown = None
                if hasattr(raw_result, "markdown"):
                    if hasattr(raw_result.markdown, "raw_markdown"):
                        fallback_markdown = raw_result.markdown.raw_markdown
                    else:
                        fallback_markdown = str(raw_result.markdown)

                markdown, text, html_out = self._build_content(
                    raw_result.html,
                    raw_result.url,
                    options,
                    fallback_markdown=fallback_markdown,
                )

                # Build metadata
                metadata = Metadata()
                if (
                    options.include_metadata
                    and hasattr(raw_result, "metadata")
                    and raw_result.metadata
                ):
                    metadata = Metadata(
                        title=raw_result.metadata.get("title"),
                        description=raw_result.metadata.get("description"),
                    )

                raw_html = raw_result.html if "raw_html" in formats else None

                results.append(
                    ScrapeResult(
                        url=raw_result.url,
                        markdown=markdown,
                        text=text,
                        html=html_out,
                        raw_html=raw_html,
                        metadata=metadata,
                        scrape_time_ms=elapsed_ms,
                        success=True,
                    )
                )

            return results

        except Exception as e:
            elapsed_ms = (time.monotonic() - start_time) * 1000
            logger.exception("crawl4ai_batch_error", error=str(e))
            # Return error results for all URLs
            return [ScrapeResult.from_error(url, str(e), elapsed_ms) for url in urls]

    async def discover_urls(
        self,
        base_url: str,
        max_urls: int = 100,
        same_domain_only: bool = True,
        include_subdomains: bool = False,
    ) -> DiscoverResult:
        """
        Discover URLs on a website using Crawl4AI.

        Args:
            base_url: Base URL to start discovery
            max_urls: Maximum URLs to discover

        Returns:
            DiscoverResult with discovered URLs
        """
        start_time = time.monotonic()

        try:
            # Scrape the base URL with link extraction
            result = await self.scrape(base_url, ScrapeOptions(include_links=True))

            if not result.success:
                return DiscoverResult.from_error(
                    base_url,
                    result.error_message or "Scrape failed",
                    result.scrape_time_ms,
                )

            # Filter URLs to same domain
            from urllib.parse import urlparse

            base_domain = urlparse(base_url).netloc
            discovered: list[str] = []

            for link in result.links:
                try:
                    link_domain = urlparse(link.url).netloc
                    if same_domain_only:
                        if include_subdomains:
                            is_match = link_domain == base_domain or link_domain.endswith(
                                f".{base_domain}"
                            )
                        else:
                            is_match = link_domain == base_domain
                    else:
                        is_match = True

                    if is_match and link.url not in discovered:
                        discovered.append(link.url)
                        if len(discovered) >= max_urls:
                            break
                except Exception:
                    continue

            elapsed_ms = (time.monotonic() - start_time) * 1000

            return DiscoverResult(
                base_url=base_url,
                urls=discovered,
                total_urls=len(discovered),
                discover_time_ms=elapsed_ms,
                success=True,
            )

        except Exception as e:
            elapsed_ms = (time.monotonic() - start_time) * 1000
            return DiscoverResult.from_error(base_url, str(e), elapsed_ms)

    async def close(self) -> None:
        """Close the scraper and release browser resources."""
        if self._crawler and self._initialized:
            try:
                await self._crawler.__aexit__(None, None, None)
                logger.info("crawl4ai_closed")
            except Exception as e:
                logger.warning("crawl4ai_close_error", error=str(e))
            finally:
                self._crawler = None
                self._initialized = False
