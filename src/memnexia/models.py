"""Validated public data and JSON-compatible response models."""

import math
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator


class StrictModel(BaseModel):
    """A strict, immutable model that rejects unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def validate_id(value: str, prefix: str) -> str:
    """Require a canonical prefixed UUIDv7 identifier."""
    if type(value) is not str:
        raise ValueError("ID must be a string")
    expected = f"{prefix}_"
    if not value.startswith(expected):
        raise ValueError(f"ID must start with {expected!r}")
    raw_uuid = value[len(expected) :]
    try:
        parsed = UUID(raw_uuid)
    except ValueError as exc:
        raise ValueError("ID must contain a UUIDv7") from exc
    if parsed.version != 7 or str(parsed) != raw_uuid:
        raise ValueError("ID must contain a lowercase canonical UUIDv7")
    return value


def _validate_json(value: Any, active: set[int]) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return
    if type(value) not in (list, dict):
        raise ValueError(f"Unsupported JSON value: {type(value).__name__}")
    identity = id(value)
    if identity in active:
        raise ValueError("JSON values cannot contain cycles")
    active.add(identity)
    if type(value) is list:
        for item in value:
            _validate_json(item, active)
    else:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("JSON object keys must be strings")
            _validate_json(item, active)
    active.remove(identity)


def validate_attributes(value: Any) -> dict[str, Any]:
    """Validate an attributes mapping without coercing its JSON values."""
    if type(value) is not dict:
        raise ValueError("attributes must be a mapping")
    _validate_json(value, set())
    return value


def _validate_nonempty(value: str) -> str:
    if not value.strip():
        raise ValueError("value must not be empty")
    return value


def _validate_utc_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be RFC3339") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("timestamp must use UTC")
    return value


class ExternalRef(StrictModel):
    """Stable external identity, distinct from Memnexia revisions."""

    provider: StrictStr
    namespace: StrictStr
    kind: StrictStr
    id: StrictStr
    version: StrictStr | None = None
    digest: StrictStr | None = None

    @field_validator("provider", "namespace", "kind", "id")
    @classmethod
    def nonempty_identity(cls, value: str) -> str:
        return _validate_nonempty(value)


class SourceReference(StrictModel):
    """A fixed-version link from an Item to a Source."""

    id: StrictStr
    revision: StrictInt = Field(ge=1)
    relation: Literal["context", "supports", "contradicts"] = "context"

    @field_validator("id")
    @classmethod
    def source_id(cls, value: str) -> str:
        return validate_id(value, "src")


class Relation(StrictModel):
    """An Item-local directed relation to another Item."""

    type: StrictStr
    target_id: StrictStr
    target_revision: StrictInt | None = Field(default=None, ge=1)

    @field_validator("type")
    @classmethod
    def nonempty_type(cls, value: str) -> str:
        return _validate_nonempty(value)

    @field_validator("target_id")
    @classmethod
    def item_id(cls, value: str) -> str:
        return validate_id(value, "ki")


class ItemInput(StrictModel):
    """User-owned content accepted by item create and update operations."""

    title: StrictStr
    body: StrictStr
    type: StrictStr = "note"
    status: Literal["active"] = "active"
    tags: list[StrictStr] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_refs: list[SourceReference] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)

    @field_validator("title", "type")
    @classmethod
    def nonempty_fields(cls, value: str) -> str:
        return _validate_nonempty(value)

    @field_validator("tags")
    @classmethod
    def nonempty_tags(cls, value: list[str]) -> list[str]:
        if any(not tag.strip() for tag in value):
            raise ValueError("tags must be nonempty strings")
        return value

    @field_validator("attributes", mode="before")
    @classmethod
    def json_attributes(cls, value: Any) -> dict[str, Any]:
        return validate_attributes(value)


class SourceInput(StrictModel):
    """User-owned content accepted by Source create and update operations."""

    title: StrictStr
    body: StrictStr = ""
    external_ref: ExternalRef
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def nonempty_title(cls, value: str) -> str:
        return _validate_nonempty(value)

    @field_validator("attributes", mode="before")
    @classmethod
    def json_attributes(cls, value: Any) -> dict[str, Any]:
        return validate_attributes(value)


class _StoredDocument(StrictModel):
    """Core-managed common fields serialized in Markdown front matter."""

    schema_version: Literal[1] = 1
    id: StrictStr
    revision: StrictInt = Field(ge=1)
    title: StrictStr
    created_at: StrictStr
    updated_at: StrictStr

    @field_validator("title")
    @classmethod
    def nonempty_title(cls, value: str) -> str:
        return _validate_nonempty(value)

    @field_validator("created_at", "updated_at")
    @classmethod
    def utc_timestamp(cls, value: str) -> str:
        return _validate_utc_timestamp(value)


class ItemDocument(_StoredDocument):
    """A parsed canonical Knowledge Item document."""

    id: StrictStr
    type: StrictStr
    status: Literal["active"]
    tags: list[StrictStr]
    attributes: dict[str, Any]
    source_refs: list[SourceReference]
    relations: list[Relation]
    body: StrictStr

    @field_validator("id")
    @classmethod
    def item_id(cls, value: str) -> str:
        return validate_id(value, "ki")

    @field_validator("type")
    @classmethod
    def nonempty_type(cls, value: str) -> str:
        return _validate_nonempty(value)

    @field_validator("attributes", mode="before")
    @classmethod
    def json_attributes(cls, value: Any) -> dict[str, Any]:
        return validate_attributes(value)


class SourceDocument(_StoredDocument):
    """A parsed canonical Source document."""

    id: StrictStr
    external_ref: ExternalRef
    attributes: dict[str, Any]
    body: StrictStr

    @field_validator("id")
    @classmethod
    def source_id(cls, value: str) -> str:
        return validate_id(value, "src")

    @field_validator("attributes", mode="before")
    @classmethod
    def json_attributes(cls, value: Any) -> dict[str, Any]:
        return validate_attributes(value)


StoredDocument = ItemDocument | SourceDocument


class ErrorInfo(StrictModel):
    code: StrictStr
    message: StrictStr


class BudgetInfo(StrictModel):
    max_tokens: StrictInt | None
    estimated_tokens: StrictInt = Field(ge=0)
    count_method: Literal["utf8_bytes_div3"] = "utf8_bytes_div3"
    limited: bool = False


class WriteResult(StrictModel):
    id: StrictStr
    revision: StrictInt = Field(ge=1)
    checksum: StrictStr
    outcome: Literal["created", "updated", "unchanged"]
    index_state: Literal["current", "stale"]


class ReadResult(StrictModel):
    status: Literal["ok", "error"]
    id: StrictStr
    revision: StrictInt | None
    kind: Literal["item", "source"] | None
    is_current: bool | None
    requested_detail: Literal["reference", "overview", "full", "sections"]
    actual_detail: Literal["reference", "overview", "full", "sections"] | None
    content: dict[str, Any] | None
    checksum: StrictStr | None
    missing_sections: list[StrictStr] = Field(default_factory=list)
    budget: BudgetInfo
    error: ErrorInfo | None = None


class SearchHit(StrictModel):
    id: StrictStr
    revision: StrictInt = Field(ge=1)
    kind: Literal["item"] = "item"
    title: StrictStr
    detail: Literal["reference", "overview"]
    rank: StrictInt = Field(ge=1)
    matched_terms: list[StrictStr] = Field(default_factory=list)
    preferred_matches: StrictInt = Field(ge=0)
    content: dict[str, Any]


class RetrievalInfo(StrictModel):
    total_matches: StrictInt = Field(ge=0)
    has_more: bool
    omitted_count: StrictInt = Field(ge=0)
    index_state: Literal["current", "stale"]


class SearchResult(StrictModel):
    status: Literal["ok", "error"]
    items: list[SearchHit] = Field(default_factory=list)
    retrieval: RetrievalInfo
    budget: BudgetInfo
    error: ErrorInfo | None = None


class RebuildResult(StrictModel):
    documents: StrictInt = Field(ge=0)
    index_state: Literal["current"] = "current"
