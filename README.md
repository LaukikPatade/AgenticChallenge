# Agentic Search

A web-based system that takes a natural language topic query and returns a structured table of discovered entities with source-traced attributes — powered by Brave Search, async web scraping, and Claude.

## Live Demo

> _Coming soon — deployable on any free-tier cloud (Railway, Render, Fly.io)._

---

## Approach

### Pipeline Overview

```
User query
    │
    ├── [LLM] Schema inference  ──────────────────────────────────────┐
    │   Determine entity type + relevant columns for this query type  │
    │                                                                  │
    └── [Brave Search API] Web search  ───────────────────────────────┤
        Retrieve top 8 URLs + snippets                                │
              │                                                        │
              ▼                                                        │
    [Async scraper] Parallel page fetch                               │
    httpx + BeautifulSoup, 10s timeout per page                       │
    Falls back to search snippet on error                             │
              │                                                        │
              ▼                                   ◄────────────────────┘
    [LLM] Entity extraction (per page, parallel)
    Claude extracts entities matching the inferred schema
    Each cell value is tagged with its source URL + title
              │
              ▼
    [Merge & deduplicate]
    Name-normalized deduplication; fill nulls from secondary sources
              │
              ▼
    Structured JSON response + rendered table UI
```

### Key Design Decisions

**1. Dynamic Schema Inference**
Rather than hardcoding columns per query type, a first LLM call determines what entity type we're dealing with and which attributes would be most useful. A query about "AI startups" gets columns like Funding Stage, Founded, and HQ; a query about "pizza places" gets Rating, Price Range, and Neighborhood. This makes the system genuinely general-purpose.

**2. Per-Cell Source Attribution**
Every non-null cell value carries the source URL and page title where it was extracted from. The frontend exposes this on hover and opens the source on click. This satisfies the traceability requirement and gives users a way to verify any claim.

**3. Parallel Async Architecture**
Schema inference and web search run concurrently (they're independent). Page scraping and LLM extraction both run with `asyncio.gather`, limited by a semaphore to avoid hammering APIs. This keeps end-to-end latency well under what a sequential approach would require.

**4. Snippet Fallback**
If a page is unavailable (paywall, timeout, non-HTML), the system falls back to the Brave search snippet. This ensures no URL is completely wasted while keeping the pipeline robust.

**5. Entity Merging**
Entities found across multiple pages are deduplicated by normalized name. Null fields in a primary entity are back-filled from duplicate entities on other pages — so a company mentioned briefly on one site and in depth on another gets the best data from both.

### Trade-offs

| Decision | Trade-off |
|---|---|
| Claude for extraction | Higher quality vs. higher cost/latency than a local model |
| Brave Search (free tier) | 2,000 req/month limit; would swap to SerpAPI for production scale |
| Async httpx scraping | Fast but can't execute JavaScript; misses SPAs |
| Snippet fallback | Ensures coverage but lower quality than full page text |
| Single LLM extraction prompt per page | Simple but can't handle very long pages (capped at 12,000 chars) |

---

## Setup

### Prerequisites
- Python 3.10+
- [Brave Search API key](https://brave.com/search/api/) (free tier: 2,000 queries/month)
- [Anthropic API key](https://console.anthropic.com/)

### Install

```bash
git clone <repo-url>
cd AgenticChallenge

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Configure environment
cp .env.example .env
# Edit .env and add your API keys
```

### Run

```bash
# From project root, with venv activated
python backend/main.py
```

Then open [http://localhost:8000](http://localhost:8000).

### API

**`POST /search`**

```json
{
  "query": "AI startups in healthcare",
  "max_results": 8
}
```

**Response:**
```json
{
  "query": "AI startups in healthcare",
  "entity_type": "Startup",
  "columns": ["Name", "Founded", "HQ", "Funding Stage", "Focus Area", "Investors"],
  "entities": [
    {
      "fields": {
        "Name":          { "value": "Hippocratic AI", "source": { "url": "...", "title": "..." } },
        "Founded":       { "value": "2022",           "source": { "url": "...", "title": "..." } },
        "Focus Area":    { "value": "Clinical AI agents", "source": { ... } },
        ...
      }
    }
  ],
  "sources_searched": 8,
  "sources_used": 6
}
```

---

## Known Limitations

- **JavaScript-heavy sites**: The scraper uses plain HTTP requests; React/Next.js SPAs that render content client-side will return empty pages (mitigated by snippet fallback).
- **Paywalled content**: News sites and databases behind login walls return no useful content.
- **Brave free tier**: 2,000 requests/month. For higher volume, swap to SerpAPI or similar.
- **LLM hallucination**: Although the extraction prompt instructs the model to only extract stated facts, rare hallucinations can occur — source attribution lets users verify.
- **Cost**: Each query uses ~3–8 Claude API calls. At claude-sonnet-4-6 pricing this is roughly $0.01–0.05 per query.
- **No caching**: Repeated identical queries re-run the full pipeline. A Redis cache on query → response would be a straightforward improvement.

---

## Project Structure

```
AgenticChallenge/
├── backend/
│   ├── main.py         # FastAPI app, routing, static file serving
│   ├── pipeline.py     # Pipeline orchestration
│   ├── search.py       # Brave Search API integration
│   ├── scraper.py      # Async httpx scraping + text extraction
│   ├── extractor.py    # Claude-powered schema inference & entity extraction
│   ├── models.py       # Pydantic response models
│   └── requirements.txt
├── frontend/
│   └── index.html      # Single-page UI (vanilla JS + Tailwind CDN)
├── .env.example
└── README.md
```
