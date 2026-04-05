"""
Orchestrates the full search → scrape → extract → return pipeline.
"""

import asyncio
from search import brave_search
from scraper import scrape_urls
from extractor import infer_schema, extract_all
from models import SearchResponse


async def run_pipeline(query: str, max_results: int = 8) -> SearchResponse:
    # Step 1: Schema inference and web search in parallel (independent)
    schema_task = asyncio.create_task(infer_schema(query))
    search_task = asyncio.create_task(brave_search(query, count=max_results))

    entity_type, columns = await schema_task
    search_results = await search_task

    # Step 2: Scrape all pages concurrently
    pages = await scrape_urls(search_results)

    # Filter pages with meaningful content (at least 200 chars)
    good_pages = [p for p in pages if len(p.get("content", "")) >= 200]
    sources_used = len(good_pages)

    # Fallback: if all pages failed, use snippets from search results
    if not good_pages:
        good_pages = pages

    # Step 3: Extract entities from all pages concurrently
    entities = await extract_all(good_pages, entity_type, columns)

    return SearchResponse(
        query=query,
        entity_type=entity_type,
        columns=columns,
        entities=entities,
        sources_searched=len(search_results),
        sources_used=sources_used,
    )
