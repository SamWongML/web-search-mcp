# Web Search MCP

A lightweight, high-performance Model Context Protocol (MCP) server for web search and scraping. Designed as a self-hosted alternative to Firecrawl MCP, supporting multiple search providers with automatic fallback.

## Features

- **Multiple Search Providers**: SerpAPI, Tavily Search, Brave Search, DuckDuckGo
- **Automatic Fallback**: Seamlessly falls back to next provider on failure
- **Web Scraping**: Extract clean markdown from any webpage
- **Search + Scrape**: Optionally attach scraped content to search results
- **Batch Operations**: Scrape multiple URLs concurrently
- **URL Discovery**: Find all links on a webpage
- **Rate Limiting**: Built-in rate limiting per provider
- **Caching**: LRU cache with configurable TTL
- **Docker Ready**: Production-ready containerization
- **Comprehensive Tests**: Unit, integration, E2E, and Docker test suites

## Installation

### Using uv (Recommended)

```bash
# Install dependencies
uv sync

# With dev dependencies
uv sync --group dev
```

### Using Docker

```bash
cd docker
docker-compose up -d
```

## Configuration

Create a `.env` file based on `.env.example`:

```bash
cp .env.example .env
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `WEBSEARCH_HOST` | `0.0.0.0` | Server host |
| `WEBSEARCH_PORT` | `8000` | Server port |
| `WEBSEARCH_LOG_LEVEL` | `INFO` | Logging level |
| `WEBSEARCH_SERPAPI_KEY` | - | SerpAPI key (optional) |
| `WEBSEARCH_TAVILY_API_KEY` | - | Tavily Search API key (optional) |
| `WEBSEARCH_BRAVE_API_KEY` | - | Brave Search API key (optional) |
| `WEBSEARCH_USE_BROWSER_SCRAPER` | `true` | Prefer Crawl4AI, fallback to Trafilatura |
| `WEBSEARCH_CACHE_TTL_SECONDS` | `3600` | Cache time-to-live |
| `WEBSEARCH_CACHE_MAX_SIZE` | `1000` | Maximum cache entries |
| `WEBSEARCH_SEARCH_SCRAPE_MAX_CONCURRENT` | `5` | Max concurrent scrapes in `web_search` |
| `WEBSEARCH_DEFAULT_SCRAPE_FORMATS` | `markdown` | Default scrape output formats |
| `WEBSEARCH_DEFAULT_ONLY_MAIN_CONTENT` | `true` | Default main-content filtering |

## Usage

### Running the Server

```bash
# With uv
uv run python -m web_search_mcp

# Or with uvicorn
uv run uvicorn web_search_mcp.app:app --host 0.0.0.0 --port 8000

# Or with Docker
docker-compose -f docker/docker-compose.yml up
```

### MCP Tools

The server exposes five MCP tools:

#### 1. web_search

Search the web using configured providers with automatic fallback. Optionally attach scraped content.

```json
{
  "query": "python async programming",
  "max_results": 10,
  "language": "en",
  "region": "us",
  "safe_search": true,
  "include_domains": ["docs.python.org"],
  "scrape_options": {
    "formats": ["markdown", "text"],
    "only_main_content": true,
    "max_length": 20000
  },
  "max_scrape_results": 5
}
```

#### 2. scrape_url

Scrape a single URL and extract clean markdown content.

```json
{
  "url": "https://example.com/article",
  "include_links": true,
  "include_images": false,
  "formats": ["markdown", "text"],
  "only_main_content": true,
  "include_tags": ["main"],
  "exclude_tags": [".ads"],
  "max_length": 20000
}
```

#### 3. batch_scrape

Scrape multiple URLs concurrently.

```json
{
  "urls": [
    "https://example.com/page1",
    "https://example.com/page2"
  ],
  "max_concurrent": 5,
  "include_links": false,
  "formats": ["markdown"]
}
```

#### 4. discover_urls

Discover all links on a webpage.

```json
{
  "url": "https://example.com",
  "max_urls": 100
}
```

#### 5. map_urls

Map URLs on a site with optional filters.

```json
{
  "url": "https://example.com",
  "max_urls": 200,
  "search": "docs",
  "same_domain_only": true,
  "include_subdomains": false,
  "exclude_patterns": ["\\?utm_"]
}
```

### Connecting from Claude Code

Add to your Claude Code MCP configuration:

```json
{
  "mcpServers": {
    "web-search": {
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

### Health Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Server info and available tools |
| `GET /health` | Detailed health check |
| `GET /ready` | Readiness probe (K8s) |
| `GET /alive` | Liveness probe (K8s) |

## Architecture

```
src/web_search_mcp/
├── config/          # Settings and configuration
├── models/          # Pydantic data models
├── providers/       # Search provider implementations
│   ├── serpapi.py
│   ├── tavily.py
│   ├── brave.py
│   └── duckduckgo.py
├── scrapers/        # Web scraper implementations
│   ├── trafilatura_scraper.py
│   ├── crawl4ai_scraper.py
│   └── jina_reader.py
├── tools/           # MCP tool definitions
├── utils/           # Utilities (cache, rate limiter)
├── app.py           # Starlette ASGI application
└── server.py        # FastMCP server setup
```

## Provider Priority

Providers are tried in order until one succeeds:

1. **Tavily Search** (requires `WEBSEARCH_TAVILY_API_KEY`)
2. **DuckDuckGo** (always available fallback)
3. **SerpAPI** (requires `WEBSEARCH_SERPAPI_KEY`)
4. **Brave Search** (requires `WEBSEARCH_BRAVE_API_KEY`)

## Development

### Setup

```bash
# Install uv if not already installed
curl -LsSf https://astral.sh/uv/install.sh | sh

# Sync dependencies, including dev tools
uv sync --group dev
```

### Running Tests

```bash
# All tests
uv run pytest

# Unit tests only
uv run pytest tests/unit/

# Integration tests
uv run pytest tests/integration/

# E2E tests
uv run pytest tests/e2e/

# Docker tests (requires Docker)
uv run pytest tests/docker/ -m docker

# With coverage
uv run pytest --cov=web_search_mcp --cov-report=html
```

### Code Quality

```bash
# Format code
uv run ruff format .

# Lint
uv run ruff check .

# Type check (primary)
uv run pyright

# Install local pre-commit hooks
uv run pre-commit install
uv run pre-commit run --all-files
```

### Reproducible Dependency Workflow

```bash
# Verify lock file is current
uv lock --check

# Sync exactly from lock file
uv sync --frozen --group dev
```

## Docker

### Development

```bash
cd docker
docker-compose -f docker-compose.yml up --build
```

### Production

```bash
cd docker
docker-compose -f docker-compose.prod.yml up -d
```

### Building Images

```bash
# Development image
docker build -f docker/Dockerfile.dev -t web-search-mcp:dev .

# Production image
docker build -f docker/Dockerfile -t web-search-mcp:latest .
```

## API Limits

| Provider | Free Tier |
|----------|-----------|
| SerpAPI | 100/month |
| Tavily | 1,000/month |
| Brave Search | 2000/month |
| DuckDuckGo | Unlimited (unofficial) |

## Release Policy

- Tag format: `vX.Y.Z` (for example, `v0.2.0`)
- CI release workflow builds distributions and publishes to PyPI via Trusted Publishing (OIDC)
- Create the `pypi` GitHub Environment before enabling production publishes

## License

MIT
