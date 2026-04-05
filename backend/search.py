import httpx
import os
from typing import Any


BRAVE_API_KEY = os.getenv("BRAVE_API_KEY", "")
BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"


async def brave_search(query: str, count: int = 10) -> list[dict[str, Any]]:
    """Search the web using Brave Search API. Returns list of result dicts."""
    if not BRAVE_API_KEY:
        raise ValueError("BRAVE_API_KEY not set")

    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "X-Subscription-Token": BRAVE_API_KEY,
    }
    params = {
        "q": query,
        "count": min(count, 20),
        "text_decorations": False,
        "search_lang": "en",
    }

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(BRAVE_SEARCH_URL, headers=headers, params=params)
        resp.raise_for_status()
        data = resp.json()

    results = []
    for item in data.get("web", {}).get("results", []):
        results.append(
            {
                "url": item.get("url", ""),
                "title": item.get("title", ""),
                "snippet": item.get("description", ""),
            }
        )
    return results
