"""
LLM-powered extraction using Claude (Anthropic) with OpenRouter as fallback.
Two-phase approach:
  1. Schema inference  – given the query, decide entity type + columns
  2. Entity extraction – for each page, extract entities matching the schema
"""

import json
import os
import asyncio
import re
import httpx
from models import CellValue, Entity, Source

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

# Use Anthropic if key is available, else fall back to OpenRouter
USE_ANTHROPIC = bool(ANTHROPIC_API_KEY)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-haiku-4-5-20251001"  # fast & cheap

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-super-120b-a12b:free")


# ---------------------------------------------------------------------------
# Unified LLM call (Anthropic or OpenRouter)
# ---------------------------------------------------------------------------

async def _chat(system: str, user: str, max_tokens: int = 512) -> str:
    """Call the configured LLM. Returns assistant message text."""
    if USE_ANTHROPIC:
        return await _anthropic_chat(system, user, max_tokens)
    return await _openrouter_chat(system, user, max_tokens)


async def _anthropic_chat(system: str, user: str, max_tokens: int) -> str:
    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(ANTHROPIC_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["content"][0]["text"].strip()


async def _openrouter_chat(system: str, user: str, max_tokens: int) -> str:
    if not OPENROUTER_API_KEY:
        raise ValueError("Neither ANTHROPIC_API_KEY nor OPENROUTER_API_KEY is set")
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:8000",
        "X-Title": "Agentic Search",
    }
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
        "temperature": 0,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(OPENROUTER_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def _extract_json(text: str) -> str:
    """
    Robustly extract the first complete JSON object or array from text.
    Handles markdown fences, leading/trailing prose, and partial completions.
    """
    text = re.sub(r"^```(?:json)?\s*", "", text.strip())
    text = re.sub(r"\s*```$", "", text).strip()

    # Try full text first
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # Find the first '[' or '{' and scan backwards from end for valid JSON
    for start_char in ["[", "{"]:
        idx = text.find(start_char)
        if idx == -1:
            continue
        for end_idx in range(len(text), idx, -1):
            candidate = text[idx:end_idx]
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                continue

    raise ValueError(f"No valid JSON found in model output: {text[:200]!r}")


# ---------------------------------------------------------------------------
# Phase 1: Schema inference
# ---------------------------------------------------------------------------

SCHEMA_SYSTEM = (
    "You are a data schema designer. Given a search query, determine the type of "
    "entity being searched for and the most useful attributes (columns) to extract.\n\n"
    "Respond ONLY with valid JSON in exactly this format:\n"
    '{"entity_type": "<singular label, e.g. Startup>", "columns": ["Name", "col2", ...]}\n\n'
    "Rules:\n"
    "- Always include \"Name\" as the first column.\n"
    "- Choose 4-7 additional columns most informative for this query.\n"
    "- Column names: concise title-case, 2-4 words max.\n"
    "- No columns that are almost never available for this entity type."
)


async def infer_schema(query: str) -> tuple[str, list[str]]:
    """Returns (entity_type, [columns])."""
    raw = await _chat(system=SCHEMA_SYSTEM, user=f"Query: {query}", max_tokens=512)
    data = json.loads(_extract_json(raw))
    entity_type = data["entity_type"]
    columns: list[str] = data["columns"]
    if columns[0].lower() != "name":
        columns = ["Name"] + [c for c in columns if c.lower() != "name"]
    return entity_type, columns


# ---------------------------------------------------------------------------
# Phase 2: Entity extraction from a single page
# ---------------------------------------------------------------------------

EXTRACT_SYSTEM = (
    "You are a precise information extractor. Given a web page's text content and a "
    "list of attribute columns, extract all distinct entities of the specified type.\n\n"
    "Respond ONLY with a valid JSON array of objects. Each object maps column names to "
    "their values. Use null if a value is not found.\n\n"
    "Example:\n"
    '[{"Name":"Acme Corp","Founded":"2019","Funding":"$5M"},{"Name":"Beta Inc","Founded":null}]\n\n'
    "Rules:\n"
    "- Extract only clearly stated facts — do not invent or infer values.\n"
    "- \"Name\" must always be a non-null string; skip entities with no name.\n"
    "- Keep values concise (under 120 characters).\n"
    "- If the page contains no relevant entities, return []."
)


async def extract_entities_from_page(
    page: dict,
    entity_type: str,
    columns: list[str],
) -> list[Entity]:
    content = page.get("content", "").strip()
    if not content:
        return []

    source = Source(
        url=page["url"],
        title=page.get("title", page["url"]),
        snippet=page.get("snippet", ""),
    )

    user_prompt = (
        f"Entity type: {entity_type}\n"
        f"Columns: {json.dumps(columns)}\n\n"
        f"Page URL: {page['url']}\n"
        f"Page content:\n{content}"
    )

    try:
        raw = await _chat(system=EXTRACT_SYSTEM, user=user_prompt, max_tokens=2048)
        rows = json.loads(_extract_json(raw))
    except Exception:
        return []

    entities = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("Name") or row.get("name")
        if not name:
            continue
        fields: dict[str, CellValue] = {}
        for col in columns:
            val = row.get(col)
            fields[col] = CellValue(
                value=val,
                source=source if val is not None else None,
            )
        entities.append(Entity(fields=fields))
    return entities


# ---------------------------------------------------------------------------
# Phase 3: Merge & deduplicate entities across pages
# ---------------------------------------------------------------------------

def _normalize_name(name: str) -> str:
    return name.lower().strip().replace(",", "").replace(".", "").replace("-", " ")


def merge_entities(all_entities: list[Entity], columns: list[str]) -> list[Entity]:
    seen: dict[str, Entity] = {}

    for entity in all_entities:
        name_cell = entity.fields.get("Name")
        if not name_cell or not name_cell.value:
            continue
        key = _normalize_name(str(name_cell.value))

        if key not in seen:
            seen[key] = entity
        else:
            existing = seen[key]
            for col in columns:
                existing_cell = existing.fields.get(col)
                new_cell = entity.fields.get(col)
                if (
                    new_cell
                    and new_cell.value is not None
                    and (not existing_cell or existing_cell.value is None)
                ):
                    existing.fields[col] = new_cell

    result = list(seen.values())
    result.sort(
        key=lambda e: (
            -sum(1 for c in e.fields.values() if c.value is not None),
            str(e.fields.get("Name", CellValue(value="")).value).lower(),
        )
    )
    return result


# ---------------------------------------------------------------------------
# Parallel extraction across all pages
# ---------------------------------------------------------------------------

async def extract_all(
    pages: list[dict],
    entity_type: str,
    columns: list[str],
    concurrency: int = 4,
) -> list[Entity]:
    sem = asyncio.Semaphore(concurrency)

    async def _bounded(page: dict) -> list[Entity]:
        async with sem:
            return await extract_entities_from_page(page, entity_type, columns)

    results = await asyncio.gather(*[_bounded(p) for p in pages])
    flat = [e for batch in results for e in batch]
    return merge_entities(flat, columns)
