import asyncio
import httpx
from bs4 import BeautifulSoup


# Tags that rarely contain useful body content
_SKIP_TAGS = {"script", "style", "nav", "footer", "header", "aside", "noscript", "form"}

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

MAX_CONTENT_CHARS = 12_000  # keep LLM prompts manageable


def _extract_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(list(_SKIP_TAGS)):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    # Collapse blank lines
    lines = [l for l in text.splitlines() if l.strip()]
    return "\n".join(lines)[:MAX_CONTENT_CHARS]


async def _fetch_one(client: httpx.AsyncClient, url: str, snippet: str) -> dict:
    """Fetch a single URL. Falls back to snippet on failure."""
    try:
        resp = await client.get(url, headers=_HEADERS, follow_redirects=True, timeout=10)
        if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
            return {"url": url, "content": _extract_text(resp.text), "ok": True}
    except Exception:
        pass
    # Fallback: use the search snippet so we at least have something
    return {"url": url, "content": snippet, "ok": False}


async def scrape_urls(results: list[dict]) -> list[dict]:
    """
    Scrape all URLs concurrently.
    Each result dict must have keys: url, snippet, title.
    Returns list of dicts: {url, title, content, ok}
    """
    async with httpx.AsyncClient(timeout=15) as client:
        tasks = [
            _fetch_one(client, r["url"], r.get("snippet", ""))
            for r in results
        ]
        pages = await asyncio.gather(*tasks)

    # Attach title back
    for page, result in zip(pages, results):
        page["title"] = result.get("title", "")
        page["snippet"] = result.get("snippet", "")

    return pages
