"""Validated Item search, deterministic ranking, and budget selection."""

import math
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from memnexia import index
from memnexia.budget import (
    document_view,
    estimated_tokens,
    finalize_search_budget,
    validate_budget,
)
from memnexia.errors import ExternalChangeError, IndexUnavailableError, InputError, MemnexiaError
from memnexia.models import (
    BudgetInfo,
    ErrorInfo,
    ItemDocument,
    RetrievalInfo,
    SearchHit,
    SearchResult,
)
from memnexia.storage import WorkspaceStorage


@dataclass(frozen=True)
class _Condition:
    key: str
    value: Any


@dataclass(frozen=True)
class _Candidate:
    document: ItemDocument
    matched_terms: tuple[str, ...]
    preferred_matches: int


def _conditions(value: Mapping[str, Any] | None, name: str) -> list[_Condition]:
    if value is None:
        return []
    if not isinstance(value, Mapping):
        raise InputError(f"{name} must be a mapping")
    result = []
    for key, expected in value.items():
        if type(key) is not str:
            raise InputError(f"{name} keys must be strings")
        if key in {"id", "type", "status"}:
            if type(expected) is not str:
                raise InputError(f"{name}[{key!r}] must be a string")
        elif key == "tags":
            if (
                type(expected) is not list
                or not expected
                or any(type(tag) is not str or not tag.strip() for tag in expected)
            ):
                raise InputError(f"{name}['tags'] must be a nonempty list of nonempty strings")
        elif key.startswith("attributes."):
            attribute = key.removeprefix("attributes.")
            if not attribute or "." in attribute:
                raise InputError(f"nested or empty attribute filter is unsupported: {key!r}")
            if expected is not None and type(expected) not in (str, bool, int, float):
                raise InputError(f"{name}[{key!r}] must be a JSON scalar")
            if type(expected) is float and not math.isfinite(expected):
                raise InputError(f"{name}[{key!r}] must be finite")
        else:
            raise InputError(f"unsupported {name} key: {key!r}")
        result.append(_Condition(key, expected))
    return result


def _matches(document: ItemDocument, tags: set[str], conditions: list[_Condition]) -> bool:
    for condition in conditions:
        key, expected = condition.key, condition.value
        if key == "id":
            actual: Any = document.id
        elif key == "type":
            actual = document.type
        elif key == "status":
            actual = document.status
        elif key == "tags":
            if not set(expected).issubset(tags):
                return False
            continue
        else:
            attribute = key.removeprefix("attributes.")
            if attribute not in document.attributes:
                return False
            actual = document.attributes[attribute]
        if type(actual) is not type(expected) or actual != expected:
            return False
    return True


def _terms(query: str) -> tuple[str, list[str]]:
    normalized = unicodedata.normalize("NFKC", query).casefold()
    if "\0" in normalized:
        raise InputError("query must not contain NUL characters")
    terms = list(dict.fromkeys(normalized.split()))
    return normalized, terms


def validate_search_request(
    query: str,
    *,
    filters: Mapping[str, Any] | None,
    preferred: Mapping[str, Any] | None,
    limit: int,
    max_tokens: int | None,
) -> None:
    if type(query) is not str:
        raise InputError("query must be a string")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise InputError("limit must be an integer from 1 through 100")
    try:
        validate_budget(max_tokens)
    except ValueError as exc:
        raise InputError(str(exc)) from exc
    _conditions(filters, "filters")
    _conditions(preferred, "preferred")
    _terms(query)


def _hit(candidate: _Candidate, rank: int, detail: Literal["reference", "overview"]) -> SearchHit:
    content, _ = document_view(candidate.document, detail)
    return SearchHit(
        id=candidate.document.id,
        revision=candidate.document.revision,
        title=candidate.document.title,
        detail=detail,
        rank=rank,
        matched_terms=list(candidate.matched_terms),
        preferred_matches=candidate.preferred_matches,
        content=content,
    )


def _result(
    hits: list[SearchHit],
    total: int,
    max_tokens: int | None,
    *,
    limited: bool,
    error: ErrorInfo | None = None,
) -> SearchResult:
    result = SearchResult(
        status="error" if error else "ok",
        items=hits,
        retrieval=RetrievalInfo(
            total_matches=total,
            has_more=total > len(hits),
            omitted_count=max(0, total - len(hits)),
            index_state=(
                "stale" if error is not None and error.code != "budget_too_small" else "current"
            ),
        ),
        budget=BudgetInfo(max_tokens=max_tokens, estimated_tokens=0, limited=limited),
        error=error,
    )
    return finalize_search_budget(result, max_tokens, limited)


def _fits(result: SearchResult, maximum: int) -> bool:
    return estimated_tokens(result) <= maximum


def search_items(
    root: Path,
    storage: WorkspaceStorage,
    query: str,
    *,
    filters: Mapping[str, Any] | None,
    preferred: Mapping[str, Any] | None,
    limit: int,
    max_tokens: int | None,
) -> SearchResult:
    validate_search_request(
        query, filters=filters, preferred=preferred, limit=limit, max_tokens=max_tokens
    )
    filter_conditions = _conditions(filters, "filters")
    preferred_conditions = _conditions(preferred, "preferred")
    normalized_query, terms = _terms(query)
    rows = index.all_item_rows(root)
    rows_by_id = {row["id"]: row for row in rows}
    matched = index.text_candidates(root, terms) if terms else {}
    candidate_ids = set(matched)
    if query in rows_by_id:
        candidate_ids.add(query)
    if not terms:
        candidate_ids = set(rows_by_id)
    tag_index = index.item_tags(root)

    candidates: list[tuple[tuple[Any, ...], _Candidate]] = []
    for identifier in candidate_ids:
        row = rows_by_id.get(identifier)
        if row is None:
            continue
        try:
            stored = storage.read(identifier)
        except (MemnexiaError, OSError) as exc:
            raise ExternalChangeError(
                f"search candidate cannot be read: {identifier}: {exc}"
            ) from exc
        document = stored.document
        if not isinstance(document, ItemDocument):
            continue
        if document.revision != row["revision"] or stored.checksum != row["checksum"]:
            raise ExternalChangeError(f"search candidate changed outside the index: {identifier}")
        tags = tag_index.get(identifier, set())
        if not _matches(document, tags, filter_conditions):
            continue
        matched_set = matched.get(identifier, set())
        matched_terms = tuple(term for term in terms if term in matched_set)
        preferred_matches = sum(
            _matches(document, tags, [_Condition(condition.key, condition.value)])
            for condition in preferred_conditions
        )
        title_normalized = index.normalize_search_text(document.title)
        exact_id = int(identifier == query)
        exact_title = int(bool(normalized_query) and title_normalized == normalized_query)
        title_term_count = sum(term in title_normalized for term in matched_terms)
        candidate = _Candidate(document, matched_terms, preferred_matches)
        rank_key: tuple[Any, ...]
        if terms:
            rank_key = (
                -exact_id,
                -exact_title,
                -len(matched_terms),
                -title_term_count,
                -preferred_matches,
                identifier,
            )
        else:
            rank_key = (-preferred_matches, identifier)
        candidates.append((rank_key, candidate))
    ranked = [candidate for _, candidate in sorted(candidates, key=lambda entry: entry[0])]
    total = len(ranked)
    selected = ranked[:limit]
    target_count = len(selected)

    if max_tokens is None:
        hits = [
            _hit(candidate, position, "overview") for position, candidate in enumerate(selected, 1)
        ]
        return _result(hits, total, None, limited=False)
    if not selected:
        empty_result = _result([], total, max_tokens, limited=False)
        if not _fits(empty_result, max_tokens):
            return _result([], total, max_tokens, limited=True)
        return empty_result

    reference_hits: list[SearchHit] = []
    for position, candidate in enumerate(selected, 1):
        trial_hits = [*reference_hits, _hit(candidate, position, "reference")]
        trial = _result(
            trial_hits,
            total,
            max_tokens,
            limited=True,
        )
        if not _fits(trial, max_tokens):
            break
        reference_hits = trial_hits
    if not reference_hits:
        error = ErrorInfo(
            code="budget_too_small",
            message=f"budget cannot contain a reference for {total} matching item(s)",
        )
        return _result([], total, max_tokens, limited=True, error=error)

    hits = reference_hits
    for index_in_hits, candidate in enumerate(selected[: len(hits)]):
        trial_hits = list(hits)
        trial_hits[index_in_hits] = _hit(candidate, index_in_hits + 1, "overview")
        trial_limited = len(trial_hits) < target_count or any(
            hit.detail == "reference" for hit in trial_hits
        )
        trial = _result(trial_hits, total, max_tokens, limited=trial_limited)
        if _fits(trial, max_tokens):
            hits = trial_hits

    if not any(hit.detail == "overview" for hit in hits):
        top = _hit(selected[0], 1, "overview")
        trial_hits = [top]
        trial = _result(trial_hits, total, max_tokens, limited=True)
        if _fits(trial, max_tokens):
            for position, candidate in enumerate(selected[1:], 2):
                proposed = [*trial_hits, _hit(candidate, position, "reference")]
                proposed_result = _result(proposed, total, max_tokens, limited=True)
                if not _fits(proposed_result, max_tokens):
                    break
                trial_hits = proposed
            hits = trial_hits

    limited = len(hits) < target_count or any(hit.detail == "reference" for hit in hits)
    result = _result(hits, total, max_tokens, limited=limited)
    if not _fits(result, max_tokens):
        raise IndexUnavailableError("budget selection produced an over-budget response")
    return result
