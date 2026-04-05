from pydantic import BaseModel
from typing import Any


class Source(BaseModel):
    url: str
    title: str
    snippet: str = ""


class CellValue(BaseModel):
    value: Any
    source: Source | None = None


class Entity(BaseModel):
    # entity_name is always present; all other fields are dynamic
    fields: dict[str, CellValue]


class SearchResponse(BaseModel):
    query: str
    entity_type: str
    columns: list[str]
    entities: list[Entity]
    sources_searched: int
    sources_used: int
    cached: bool = False


class SearchRequest(BaseModel):
    query: str
    max_results: int = 8
