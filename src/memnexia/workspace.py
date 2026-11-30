"""Public Workspace API for canonical Items, Sources, and search."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from memnexia import index
from memnexia.budget import (
    document_view,
    finalize_search_budget,
    read_result,
    validate_budget,
)
from memnexia.errors import (
    ConflictError,
    ExternalChangeError,
    IndexUnavailableError,
    InputError,
    MemnexiaError,
    NotFoundError,
    ReferentialIntegrityError,
    WorkspaceError,
)
from memnexia.markdown import normalize_newlines, serialize_document
from memnexia.models import (
    BudgetInfo,
    ErrorInfo,
    ItemDocument,
    ItemInput,
    ReadResult,
    RebuildResult,
    RetrievalInfo,
    SearchResult,
    SourceDocument,
    SourceInput,
    WriteResult,
    validate_id,
)
from memnexia.retrieval import search_items, validate_search_request
from memnexia.storage import (
    Kind,
    StoredFile,
    WorkspaceStorage,
    kind_from_id,
    new_id,
    sha256,
    utc_timestamp,
)

Detail = Literal["reference", "overview", "full", "sections"]


def _as_item_input(value: ItemInput | Mapping[str, Any]) -> ItemInput:
    if isinstance(value, ItemInput):
        return value
    if not isinstance(value, Mapping):
        raise InputError("item content must be ItemInput or a mapping")
    try:
        return ItemInput.model_validate(value)
    except ValidationError as exc:
        raise InputError(str(exc)) from exc


def _as_source_input(value: SourceInput | Mapping[str, Any]) -> SourceInput:
    if isinstance(value, SourceInput):
        return value
    if not isinstance(value, Mapping):
        raise InputError("Source content must be SourceInput or a mapping")
    try:
        return SourceInput.model_validate(value)
    except ValidationError as exc:
        raise InputError(str(exc)) from exc


def _canonical_content(value: ItemInput | SourceInput | ItemDocument | SourceDocument) -> str:
    data = value.model_dump(
        mode="json", exclude={"schema_version", "id", "revision", "created_at", "updated_at"}
    )
    if "body" in data:
        data["body"] = normalize_newlines(data["body"])
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _source_key(document: SourceDocument) -> tuple[str, str, str, str]:
    ref = document.external_ref
    return ref.provider, ref.namespace, ref.kind, ref.id


class Workspace:
    """Single-writer local workspace with Markdown as its only canonical store."""

    def __init__(self, root: Path, *, index_state: Literal["current", "stale"]) -> None:
        self.root = root
        self._storage = WorkspaceStorage(root)
        self._index_state = index_state
        self._diagnostics: tuple[str, ...] = ()
        self._closed = False

    @classmethod
    def init(cls, path: str | Path) -> Workspace:
        """Create a new empty workspace; refuse to initialize over existing content."""
        root = Path(path).expanduser().resolve()
        if root.exists() and any(root.iterdir()):
            raise WorkspaceError(f"refusing to initialize a nonempty directory: {root}")
        root.mkdir(parents=True, exist_ok=True)
        for directory in ("items", "sources", "history/items", "history/sources", ".index"):
            (root / directory).mkdir(parents=True, exist_ok=True)
        try:
            index.initialize(root)
        except Exception as exc:
            raise WorkspaceError(f"unable to initialize workspace index: {exc}") from exc
        return cls(root, index_state="current")

    @classmethod
    def open(cls, path: str | Path) -> Workspace:
        """Open an existing workspace and retain any index diagnostics."""
        root = Path(path).expanduser().resolve()
        if not root.is_dir() or not (root / "items").is_dir() or not (root / "sources").is_dir():
            raise WorkspaceError(f"not an initialized Memnexia workspace: {root}")
        workspace = cls(root, index_state="stale")
        try:
            files = workspace._validated_current_files()
            inspection = index.inspect(root, files, workspace._storage)
            workspace._index_state = "current" if inspection.current else "stale"
            workspace._diagnostics = inspection.conflicts
            if not inspection.usable and not workspace._diagnostics:
                workspace._diagnostics = ("index is absent or has an unsupported format",)
            elif (root / ".index" / "dirty").exists() and not workspace._diagnostics:
                workspace._diagnostics = ("index is marked dirty and needs reconstruction",)
        except (MemnexiaError, OSError) as exc:
            workspace._index_state = "stale"
            workspace._diagnostics = (str(exc),)
        return workspace

    @property
    def index_state(self) -> Literal["current", "stale"]:
        self._assert_open()
        if self._index_state == "current" and (
            (self.root / ".index" / "dirty").exists() or not index.is_usable(self.root)
        ):
            return "stale"
        return self._index_state

    @property
    def diagnostics(self) -> tuple[str, ...]:
        self._assert_open()
        return self._diagnostics

    def __enter__(self) -> Workspace:
        self._assert_open()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def close(self) -> None:
        self._closed = True

    def _assert_open(self) -> None:
        if self._closed:
            raise WorkspaceError("workspace is closed")

    def _validated_current_files(self) -> list[StoredFile]:
        files = self._storage.scan_current()
        keys: dict[tuple[str, str, str, str], str] = {}
        for stored in files:
            document = stored.document
            if isinstance(document, SourceDocument):
                key = _source_key(document)
                previous_id = keys.get(key)
                if previous_id is not None and previous_id != document.id:
                    raise ReferentialIntegrityError(
                        f"Source external key is used by both {previous_id} and {document.id}"
                    )
                keys[key] = document.id
        for stored in files:
            if isinstance(stored.document, ItemDocument):
                self._storage.validate_references(stored.document)
        return files

    def _assert_index_matches(self, stored: StoredFile) -> None:
        records = index.snapshot(self.root)
        if records is None:
            return
        current_kind: Kind = "item" if isinstance(stored.document, ItemDocument) else "source"
        previous = records.get(stored.document.id)
        dirty = (self.root / ".index" / "dirty").exists()
        if previous is None:
            if not dirty:
                raise ExternalChangeError(
                    f"canonical document is missing from the index: {stored.document.id}"
                )
            return
        previous_kind, previous_revision, previous_checksum = previous
        if previous_kind != current_kind:
            raise ExternalChangeError(f"indexed document kind changed: {stored.document.id}")
        if stored.document.revision == previous_revision:
            if stored.checksum != previous_checksum:
                raise ExternalChangeError(
                    f"same-revision checksum changed: {stored.document.id} revision {previous_revision}"
                )
            return
        history = self._storage.read_history_bytes(
            current_kind, stored.document.id, previous_revision
        )
        if (
            stored.document.revision < previous_revision
            or not dirty
            or history is None
            or sha256(history) != previous_checksum
        ):
            raise ExternalChangeError(
                f"indexed revision cannot be reconciled with {stored.document.id}"
            )

    def _index_after_write(
        self, stored: StoredFile, was_dirty: bool
    ) -> Literal["current", "stale"]:
        try:
            if was_dirty or self._index_state == "stale" or not index.is_usable(self.root):
                self.rebuild_index()
            else:
                index.upsert(self.root, stored)
                self._storage.clear_dirty()
                self._index_state = "current"
                self._diagnostics = ()
        except Exception as exc:
            self._index_state = "stale"
            self._diagnostics = (str(exc),)
        return self._index_state

    def _write_result(
        self,
        stored: StoredFile,
        outcome: Literal["created", "updated", "unchanged"],
        was_dirty: bool = False,
    ) -> WriteResult:
        state = (
            self.index_state
            if outcome == "unchanged"
            else self._index_after_write(stored, was_dirty)
        )
        return WriteResult(
            id=stored.document.id,
            revision=stored.document.revision,
            checksum=stored.checksum,
            outcome=outcome,
            index_state=state,
        )

    def _validate_references(self, document: ItemDocument) -> None:
        self._storage.validate_references(document)

    def create_item(
        self,
        content: ItemInput | Mapping[str, Any],
        *,
        id: str | None = None,
    ) -> WriteResult:
        self._assert_open()
        item = _as_item_input(content)
        if id is not None:
            try:
                validate_id(id, "ki")
            except ValueError as exc:
                raise InputError(str(exc)) from exc
        identifier = id or new_id("item")
        if self._storage.current_path("item", identifier).exists():
            existing = self._storage.read(identifier)
            self._assert_index_matches(existing)
            if _canonical_content(item) == _canonical_content(existing.document):
                return self._write_result(existing, "unchanged")
            raise ConflictError(f"Item ID already exists with different content: {identifier}")
        if self._storage.has_any_version("item", identifier):
            raise ConflictError(
                f"Item ID has historical revisions and cannot be reused: {identifier}"
            )
        now = utc_timestamp()
        try:
            document = ItemDocument(
                schema_version=1,
                id=identifier,
                revision=1,
                title=item.title,
                created_at=now,
                updated_at=now,
                type=item.type,
                status=item.status,
                tags=item.tags,
                attributes=item.attributes,
                source_refs=item.source_refs,
                relations=item.relations,
                body=normalize_newlines(item.body),
            )
        except ValidationError as exc:
            raise InputError(str(exc)) from exc
        self._validate_references(document)
        raw = serialize_document(document)
        try:
            was_dirty = self._storage.mark_dirty()
            self._storage.write_current(document, raw, create=True)
        except OSError as exc:
            raise WorkspaceError(f"unable to save Item {identifier}: {exc}") from exc
        stored = self._storage.read(identifier)
        return self._write_result(stored, "created", was_dirty)

    def update_item(
        self,
        id: str,
        content: ItemInput | Mapping[str, Any],
        *,
        expected_revision: int,
        expected_checksum: str,
    ) -> WriteResult:
        self._assert_open()
        if kind_from_id(id) != "item":
            raise InputError("update_item requires a Knowledge Item ID")
        item = _as_item_input(content)
        self._validate_precondition(expected_revision, expected_checksum)
        current = self._storage.read(id)
        self._assert_index_matches(current)
        if current.document.revision != expected_revision or current.checksum != expected_checksum:
            raise ConflictError(f"stale revision or checksum for Item {id}")
        if not isinstance(current.document, ItemDocument):
            raise InputError("ID does not identify a Knowledge Item")
        if _canonical_content(item) == _canonical_content(current.document):
            return self._write_result(current, "unchanged")
        now = utc_timestamp()
        document = ItemDocument(
            schema_version=1,
            id=id,
            revision=current.document.revision + 1,
            title=item.title,
            created_at=current.document.created_at,
            updated_at=now,
            type=item.type,
            status=item.status,
            tags=item.tags,
            attributes=item.attributes,
            source_refs=item.source_refs,
            relations=item.relations,
            body=normalize_newlines(item.body),
        )
        self._validate_references(document)
        raw = serialize_document(document)
        try:
            was_dirty = self._storage.mark_dirty()
            self._storage.save_history(current)
            self._storage.write_current(document, raw, create=False)
        except OSError as exc:
            raise WorkspaceError(f"unable to update Item {id}: {exc}") from exc
        stored = self._storage.read(id)
        return self._write_result(stored, "updated", was_dirty)

    def create_source(
        self,
        content: SourceInput | Mapping[str, Any],
        *,
        id: str | None = None,
    ) -> WriteResult:
        self._assert_open()
        source = _as_source_input(content)
        if id is not None:
            try:
                validate_id(id, "src")
            except ValueError as exc:
                raise InputError(str(exc)) from exc
        key = (
            source.external_ref.provider,
            source.external_ref.namespace,
            source.external_ref.kind,
            source.external_ref.id,
        )
        dirty = (self.root / ".index" / "dirty").exists()
        index_usable = index.is_usable(self.root)
        normal_index = self._index_state == "current" and not dirty and index_usable
        fallback_scan = not normal_index
        lookup_failed = False
        matched: StoredFile | None = None
        indexed_source_id = None
        if normal_index:
            try:
                indexed_source_id = index.source_for_key(self.root, key)
            except IndexUnavailableError as exc:
                self._index_state = "stale"
                self._diagnostics = (str(exc),)
                fallback_scan = True
                lookup_failed = True
            else:
                if indexed_source_id is not None:
                    try:
                        matched = self._storage.read(indexed_source_id)
                    except NotFoundError as exc:
                        raise ExternalChangeError(
                            f"indexed Source {indexed_source_id} is missing from canonical Markdown"
                        ) from exc
                    if not isinstance(matched.document, SourceDocument):
                        raise ExternalChangeError(
                            f"indexed Source identity resolves to a non-Source: {indexed_source_id}"
                        )
                    if _source_key(matched.document) != key:
                        raise ExternalChangeError(
                            f"indexed Source external key disagrees with Markdown: {indexed_source_id}"
                        )
        if fallback_scan:
            matched_sources = [
                stored
                for stored in self._storage.scan_current_sources()
                if isinstance(stored.document, SourceDocument)
                and _source_key(stored.document) == key
            ]
            if len(matched_sources) > 1:
                raise ReferentialIntegrityError("duplicate Source external key in canonical files")
            matched = matched_sources[0] if matched_sources else None
            if index_usable and not lookup_failed:
                try:
                    indexed_source_id = index.source_for_key(self.root, key)
                except IndexUnavailableError as exc:
                    self._index_state = "stale"
                    self._diagnostics = (str(exc),)
            if indexed_source_id is not None:
                if matched is None:
                    raise ExternalChangeError(
                        f"indexed Source {indexed_source_id} is missing from canonical Markdown"
                    )
                if matched.document.id != indexed_source_id:
                    raise ExternalChangeError("Source external key disagrees with the index")
        if matched is not None:
            self._assert_index_matches(matched)
            if id is not None and id != matched.document.id:
                raise ConflictError("explicit Source ID conflicts with the existing external key")
            if _canonical_content(source) == _canonical_content(matched.document):
                return self._write_result(matched, "unchanged")
            raise ConflictError(
                "Source external key already exists with different content; update it explicitly"
            )
        if indexed_source_id is not None:
            raise ExternalChangeError(
                f"indexed Source {indexed_source_id} is missing from canonical Markdown"
            )
        identifier = id or new_id("source")
        if self._storage.has_any_version("source", identifier):
            raise ConflictError(f"Source ID already exists: {identifier}")
        now = utc_timestamp()
        document = SourceDocument(
            schema_version=1,
            id=identifier,
            revision=1,
            title=source.title,
            created_at=now,
            updated_at=now,
            external_ref=source.external_ref,
            attributes=source.attributes,
            body=normalize_newlines(source.body),
        )
        raw = serialize_document(document)
        try:
            was_dirty = self._storage.mark_dirty()
            self._storage.write_current(document, raw, create=True)
        except OSError as exc:
            raise WorkspaceError(f"unable to save Source {identifier}: {exc}") from exc
        stored = self._storage.read(identifier)
        return self._write_result(stored, "created", was_dirty)

    def update_source(
        self,
        id: str,
        content: SourceInput | Mapping[str, Any],
        *,
        expected_revision: int,
        expected_checksum: str,
    ) -> WriteResult:
        self._assert_open()
        if kind_from_id(id) != "source":
            raise InputError("update_source requires a Source ID")
        source = _as_source_input(content)
        self._validate_precondition(expected_revision, expected_checksum)
        current = self._storage.read(id)
        self._assert_index_matches(current)
        if current.document.revision != expected_revision or current.checksum != expected_checksum:
            raise ConflictError(f"stale revision or checksum for Source {id}")
        if not isinstance(current.document, SourceDocument):
            raise InputError("ID does not identify a Source")
        source_ref = source.external_ref
        requested_key = (source_ref.provider, source_ref.namespace, source_ref.kind, source_ref.id)
        if requested_key != _source_key(current.document):
            raise ConflictError("Source external identity cannot change across revisions")
        if _canonical_content(source) == _canonical_content(current.document):
            return self._write_result(current, "unchanged")
        document = SourceDocument(
            schema_version=1,
            id=id,
            revision=current.document.revision + 1,
            title=source.title,
            created_at=current.document.created_at,
            updated_at=utc_timestamp(),
            external_ref=source.external_ref,
            attributes=source.attributes,
            body=normalize_newlines(source.body),
        )
        raw = serialize_document(document)
        try:
            was_dirty = self._storage.mark_dirty()
            self._storage.save_history(current)
            self._storage.write_current(document, raw, create=False)
        except OSError as exc:
            raise WorkspaceError(f"unable to update Source {id}: {exc}") from exc
        stored = self._storage.read(id)
        return self._write_result(stored, "updated", was_dirty)

    @staticmethod
    def _validate_precondition(expected_revision: int, expected_checksum: str) -> None:
        if type(expected_revision) is not int or expected_revision < 1:
            raise InputError("expected_revision must be a positive integer")
        if type(expected_checksum) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", expected_checksum
        ):
            raise InputError("expected_checksum must be a lowercase SHA-256 digest")

    def read(
        self,
        id: str,
        *,
        revision: int | None = None,
        detail: Detail = "full",
        sections: list[str] | None = None,
        max_tokens: int | None = None,
    ) -> ReadResult:
        self._assert_open()
        if type(detail) is not str or detail not in {"reference", "overview", "full", "sections"}:
            raise InputError(f"unsupported read detail: {detail!r}")
        try:
            validate_budget(max_tokens)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
        if detail == "sections":
            if (
                type(sections) is not list
                or not sections
                or any(type(name) is not str or not name.strip() for name in sections)
            ):
                raise InputError("sections detail requires a nonempty list of section names")
            if len(set(sections)) != len(sections):
                raise InputError("sections must not contain duplicate names")
        elif sections is not None:
            raise InputError("sections may only be supplied when detail='sections'")
        stored = self._storage.read(id, revision)
        document = stored.document
        kind: Literal["item", "source"] = "item" if isinstance(document, ItemDocument) else "source"
        if detail == "sections" and kind == "source":
            raise InputError("sections detail is not supported for Sources")
        fallbacks: list[Detail] = [detail]
        if detail in {"full", "sections"}:
            fallbacks.extend(["overview", "reference"])
        elif detail == "overview":
            fallbacks.append("reference")
        for actual in fallbacks:
            content, missing = document_view(document, actual, sections)
            response = read_result(
                identifier=document.id,
                revision=document.revision,
                kind=kind,
                is_current=stored.is_current,
                requested_detail=detail,
                actual_detail=actual,
                content=content,
                checksum=stored.checksum if actual == "full" else None,
                missing_sections=missing if actual == "sections" else [],
                max_tokens=max_tokens,
                limited=actual != detail,
            )
            if max_tokens is None or response.budget.estimated_tokens <= max_tokens:
                return response
        error = ErrorInfo(
            code="budget_too_small",
            message="budget cannot contain the minimum reference representation",
        )
        return read_result(
            identifier=document.id,
            revision=document.revision,
            kind=kind,
            is_current=stored.is_current,
            requested_detail=detail,
            actual_detail=None,
            content=None,
            checksum=None,
            max_tokens=max_tokens,
            limited=True,
            error=error,
        )

    def rebuild_index(self) -> RebuildResult:
        self._assert_open()
        try:
            files = self._validated_current_files()
            count = index.rebuild(self.root, files, self._storage)
        except (MemnexiaError, OSError) as exc:
            self._index_state = "stale"
            self._diagnostics = (str(exc),)
            raise
        self._index_state = "current"
        self._diagnostics = ()
        return RebuildResult(documents=count)

    def _ensure_search_index(self) -> None:
        dirty = (self.root / ".index" / "dirty").exists()
        if self._index_state == "current" and not dirty and index.is_usable(self.root):
            return
        self.rebuild_index()

    def search(
        self,
        query: str = "",
        *,
        filters: Mapping[str, Any] | None = None,
        preferred: Mapping[str, Any] | None = None,
        limit: int = 10,
        max_tokens: int | None = None,
    ) -> SearchResult:
        self._assert_open()
        validate_search_request(
            query, filters=filters, preferred=preferred, limit=limit, max_tokens=max_tokens
        )
        try:
            self._ensure_search_index()
            return search_items(
                self.root,
                self._storage,
                query,
                filters=filters,
                preferred=preferred,
                limit=limit,
                max_tokens=max_tokens,
            )
        except (MemnexiaError, OSError) as exc:
            self._index_state = "stale"
            self._diagnostics = (str(exc),)
            error = exc if isinstance(exc, MemnexiaError) else IndexUnavailableError(str(exc))
            return self._search_error(max_tokens, error)

    @staticmethod
    def _search_error(max_tokens: int | None, error: MemnexiaError) -> SearchResult:
        result = SearchResult(
            status="error",
            items=[],
            retrieval=RetrievalInfo(
                total_matches=0,
                has_more=False,
                omitted_count=0,
                index_state="stale",
            ),
            budget=BudgetInfo(max_tokens=max_tokens, estimated_tokens=0, limited=False),
            error=ErrorInfo(code=error.code, message=str(error)),
        )
        return finalize_search_budget(result, max_tokens, False)
