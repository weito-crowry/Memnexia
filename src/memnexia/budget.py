"""JSON-compatible retrieval views and the documented byte-based budget."""

import json
from typing import Any, Literal

from memnexia.markdown import extract_sections
from memnexia.models import (
    BudgetInfo,
    ErrorInfo,
    ItemDocument,
    ReadResult,
    SearchResult,
    SourceDocument,
    StoredDocument,
)

COUNT_METHOD: Literal["utf8_bytes_div3"] = "utf8_bytes_div3"


def validate_budget(max_tokens: int | None) -> None:
    if max_tokens is not None and (type(max_tokens) is not int or max_tokens <= 0):
        raise ValueError("max_tokens must be a positive integer or None")


def estimated_tokens(value: Any) -> int:
    """Estimate tokens as ceil(compact JSON UTF-8 bytes / 3)."""
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (len(encoded.encode("utf-8")) + 2) // 3


def finalize_read_budget(result: ReadResult, max_tokens: int | None, limited: bool) -> ReadResult:
    budget = BudgetInfo(
        max_tokens=max_tokens,
        estimated_tokens=0,
        count_method=COUNT_METHOD,
        limited=limited,
    )
    result = result.model_copy(update={"budget": budget})
    for _ in range(4):
        count = estimated_tokens(result)
        if count == result.budget.estimated_tokens:
            return result
        result = result.model_copy(
            update={"budget": result.budget.model_copy(update={"estimated_tokens": count})}
        )
    return result


def finalize_search_budget(
    result: SearchResult, max_tokens: int | None, limited: bool
) -> SearchResult:
    budget = BudgetInfo(
        max_tokens=max_tokens,
        estimated_tokens=0,
        count_method=COUNT_METHOD,
        limited=limited,
    )
    result = result.model_copy(update={"budget": budget})
    for _ in range(4):
        count = estimated_tokens(result)
        if count == result.budget.estimated_tokens:
            return result
        result = result.model_copy(
            update={"budget": result.budget.model_copy(update={"estimated_tokens": count})}
        )
    return result


def document_view(
    document: StoredDocument,
    detail: Literal["reference", "overview", "full", "sections"],
    sections: list[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    kind = "item" if isinstance(document, ItemDocument) else "source"
    content: dict[str, Any] = {
        "id": document.id,
        "revision": document.revision,
        "kind": kind,
        "title": document.title,
    }
    if detail == "reference":
        return content, []
    content.update(
        {
            "schema_version": document.schema_version,
            "created_at": document.created_at,
            "updated_at": document.updated_at,
        }
    )
    if isinstance(document, SourceDocument):
        content["external_ref"] = document.external_ref.model_dump(mode="json")
        content["attributes"] = document.attributes
        if detail == "full":
            content["body"] = document.body
        return content, []

    content.update(
        {
            "type": document.type,
            "status": document.status,
            "tags": document.tags,
            "attributes": document.attributes,
            "source_refs": [entry.model_dump(mode="json") for entry in document.source_refs],
            "relations": [entry.model_dump(mode="json") for entry in document.relations],
        }
    )
    if detail == "full":
        content["body"] = document.body
        return content, []
    section_map: dict[str, list[str]] = {}
    for name, body in extract_sections(document.body):
        section_map.setdefault(name, []).append(body)
    content["sections"] = {
        name: section_map[name][0] for name in ("Statement", "Scope", "Limitations")
    }
    if detail == "sections":
        requested = sections or []
        reserved = {"Statement", "Scope", "Limitations"}
        additional = {
            name: section_map[name]
            for name in requested
            if name not in reserved and name in section_map
        }
        missing = [name for name in requested if name not in reserved and name not in section_map]
        if additional:
            content["sections"] = {**content["sections"], **additional}
        return content, missing
    return content, []


def read_result(
    *,
    identifier: str,
    revision: int,
    kind: Literal["item", "source"],
    is_current: bool,
    requested_detail: Literal["reference", "overview", "full", "sections"],
    actual_detail: Literal["reference", "overview", "full", "sections"] | None,
    content: dict[str, Any] | None,
    checksum: str | None,
    missing_sections: list[str] | None = None,
    max_tokens: int | None,
    limited: bool = False,
    error: ErrorInfo | None = None,
) -> ReadResult:
    result = ReadResult(
        status="error" if error else "ok",
        id=identifier,
        revision=revision,
        kind=kind,
        is_current=is_current,
        requested_detail=requested_detail,
        actual_detail=actual_detail,
        content=content,
        checksum=checksum,
        missing_sections=missing_sections or [],
        budget=BudgetInfo(
            max_tokens=max_tokens,
            estimated_tokens=0,
            limited=limited,
        ),
        error=error,
    )
    return finalize_read_budget(result, max_tokens, limited)
