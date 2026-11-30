"""SQLite projections, FTS5 retrieval candidates, and index reconstruction."""

import json
import os
import sqlite3
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from memnexia.errors import ExternalChangeError, IndexUnavailableError
from memnexia.markdown import extract_sections, normalize_newlines
from memnexia.models import ItemDocument, SourceDocument
from memnexia.storage import StoredFile, WorkspaceStorage, sha256

INDEX_VERSION = 1
DATABASE_NAME = "knowledge.sqlite3"

_SCHEMA = (
    "CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE documents (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        revision INTEGER NOT NULL,
        relative_path TEXT NOT NULL,
        checksum TEXT NOT NULL,
        title TEXT NOT NULL,
        type TEXT,
        status TEXT,
        attributes_json TEXT NOT NULL,
        external_ref_json TEXT,
        source_refs_json TEXT NOT NULL,
        relations_json TEXT NOT NULL,
        section_names_json TEXT NOT NULL,
        normalized_title TEXT NOT NULL,
        normalized_body TEXT NOT NULL
    )""",
    "CREATE INDEX documents_kind_revision ON documents(kind, revision)",
    """CREATE TABLE tags (
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        tag TEXT NOT NULL,
        PRIMARY KEY (document_id, tag)
    )""",
    """CREATE TABLE source_keys (
        provider TEXT NOT NULL,
        namespace TEXT NOT NULL,
        kind TEXT NOT NULL,
        external_id TEXT NOT NULL,
        source_id TEXT NOT NULL UNIQUE REFERENCES documents(id) ON DELETE CASCADE,
        PRIMARY KEY (provider, namespace, kind, external_id)
    )""",
    """CREATE TABLE refs (
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        target_id TEXT NOT NULL,
        target_revision INTEGER,
        relation_type TEXT NOT NULL,
        PRIMARY KEY (document_id, target_id, target_revision, relation_type)
    )""",
    """CREATE VIRTUAL TABLE item_fts USING fts5(
        document_id UNINDEXED, title, body, tokenize='trigram'
    )""",
)


@dataclass(frozen=True)
class IndexInspection:
    """Index health compared with the current canonical files."""

    usable: bool
    current: bool
    conflicts: tuple[str, ...]
    records: dict[str, tuple[str, int, str]] | None


def database_path(root: Path) -> Path:
    return root / ".index" / DATABASE_NAME


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _json(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def normalize_search_text(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def external_key(document: SourceDocument) -> tuple[str, str, str, str]:
    ref = document.external_ref
    return ref.provider, ref.namespace, ref.kind, ref.id


def _projection(stored: StoredFile) -> tuple[Any, ...]:
    document = stored.document
    if isinstance(document, ItemDocument):
        kind = "item"
        content_type = document.type
        status = document.status
        attributes = document.attributes
        external_ref = None
        source_refs = [entry.model_dump(mode="json") for entry in document.source_refs]
        relations = [entry.model_dump(mode="json") for entry in document.relations]
        section_names = [name for name, _ in extract_sections(document.body)]
        tags = document.tags
    else:
        kind = "source"
        content_type = None
        status = None
        attributes = document.attributes
        external_ref = document.external_ref.model_dump(mode="json")
        source_refs = []
        relations = []
        section_names = []
        tags = []
    return (
        document.id,
        kind,
        document.revision,
        stored.relative_path,
        stored.checksum,
        document.title,
        content_type,
        status,
        _json(attributes),
        _json(external_ref) if external_ref is not None else None,
        _json(source_refs),
        _json(relations),
        _json(section_names),
        normalize_search_text(document.title),
        normalize_search_text(normalize_newlines(document.body)),
        tags,
        source_refs,
        relations,
        external_ref,
    )


def _insert_document(connection: sqlite3.Connection, stored: StoredFile) -> None:
    row = _projection(stored)
    connection.execute(
        """INSERT INTO documents (
            id, kind, revision, relative_path, checksum, title, type, status,
            attributes_json, external_ref_json, source_refs_json, relations_json,
            section_names_json, normalized_title, normalized_body
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        row[:15],
    )
    for tag in row[15]:
        connection.execute(
            "INSERT OR IGNORE INTO tags(document_id, tag) VALUES (?, ?)", (row[0], tag)
        )
    if row[18] is not None:
        ref = row[18]
        connection.execute(
            """INSERT INTO source_keys(provider, namespace, kind, external_id, source_id)
               VALUES (?, ?, ?, ?, ?)""",
            (ref["provider"], ref["namespace"], ref["kind"], ref["id"], row[0]),
        )
    for reference in row[16]:
        connection.execute(
            "INSERT OR IGNORE INTO refs(document_id, target_id, target_revision, relation_type) VALUES (?, ?, ?, ?)",
            (row[0], reference["id"], reference["revision"], reference["relation"]),
        )
    for relation in row[17]:
        connection.execute(
            "INSERT OR IGNORE INTO refs(document_id, target_id, target_revision, relation_type) VALUES (?, ?, ?, ?)",
            (row[0], relation["target_id"], relation.get("target_revision"), relation["type"]),
        )
    if isinstance(stored.document, ItemDocument):
        connection.execute(
            "INSERT INTO item_fts(document_id, title, body) VALUES (?, ?, ?)",
            (row[0], row[13], row[14]),
        )


def _create_schema(connection: sqlite3.Connection) -> None:
    for statement in _SCHEMA:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO metadata(key, value) VALUES ('index_schema_version', ?)",
        (str(INDEX_VERSION),),
    )
    connection.commit()


def initialize(root: Path) -> None:
    path = database_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = _connect(path)
    try:
        _create_schema(connection)
    finally:
        connection.close()


def snapshot(root: Path) -> dict[str, tuple[str, int, str]] | None:
    """Return current indexed identities, or None for absent/unusable indexes."""
    path = database_path(root)
    if not path.is_file():
        return None
    try:
        connection = _connect(path)
        try:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key='index_schema_version'"
            ).fetchone()
            if row is None or int(row["value"]) != INDEX_VERSION:
                return None
            return {
                record["id"]: (record["kind"], record["revision"], record["checksum"])
                for record in connection.execute(
                    "SELECT id, kind, revision, checksum FROM documents"
                )
            }
        finally:
            connection.close()
    except sqlite3.Error, ValueError, OSError:
        return None


def inspect(
    root: Path, stored_files: list[StoredFile], storage: WorkspaceStorage
) -> IndexInspection:
    records = snapshot(root)
    if records is None:
        return IndexInspection(False, False, (), None)
    dirty = (root / ".index" / "dirty").exists()
    canonical = {stored.document.id: stored for stored in stored_files}
    conflicts: list[str] = []
    for identifier, (kind, revision, checksum) in records.items():
        current_file = canonical.get(identifier)
        if current_file is None:
            conflicts.append(f"indexed document is missing from Markdown: {identifier}")
            continue
        current_kind: Literal["item", "source"] = (
            "item" if isinstance(current_file.document, ItemDocument) else "source"
        )
        if kind != current_kind:
            conflicts.append(f"indexed document kind changed: {identifier}")
        elif current_file.document.revision == revision:
            if current_file.checksum != checksum:
                conflicts.append(
                    f"same-revision checksum changed: {identifier} revision {revision}"
                )
        elif current_file.document.revision > revision and dirty:
            previous = storage.read_history_bytes(current_kind, identifier, revision)
            if previous is None or sha256(previous) != checksum:
                conflicts.append(
                    f"revision recovery cannot verify history: {identifier} revision {revision}"
                )
        else:
            conflicts.append(f"revision changed outside a dirty write: {identifier}")
    if not dirty:
        for identifier in canonical.keys() - records.keys():
            conflicts.append(f"Markdown document is absent from the index: {identifier}")
    is_current = not dirty and not conflicts and canonical.keys() == records.keys()
    return IndexInspection(True, is_current, tuple(conflicts), records)


def record(root: Path, identifier: str) -> tuple[str, int, str] | None:
    records = snapshot(root)
    return records.get(identifier) if records is not None else None


def is_usable(root: Path) -> bool:
    return snapshot(root) is not None


def upsert(root: Path, stored: StoredFile) -> None:
    path = database_path(root)
    if not is_usable(root):
        raise IndexUnavailableError("index is missing or has an unsupported schema")
    connection = _connect(path)
    try:
        connection.execute("BEGIN")
        connection.execute("DELETE FROM item_fts WHERE document_id=?", (stored.document.id,))
        connection.execute("DELETE FROM documents WHERE id=?", (stored.document.id,))
        _insert_document(connection, stored)
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def rebuild(root: Path, stored_files: list[StoredFile], storage: WorkspaceStorage) -> int:
    """Atomically replace the derived database from canonical current documents."""
    inspection = inspect(root, stored_files, storage)
    if inspection.conflicts:
        raise ExternalChangeError("; ".join(inspection.conflicts))
    directory = database_path(root).parent
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".knowledge.", suffix=".sqlite3.tmp", dir=directory
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    connection: sqlite3.Connection | None = None
    try:
        connection = _connect(temporary)
        _create_schema(connection)
        connection.execute("BEGIN")
        for stored in stored_files:
            _insert_document(connection, stored)
        connection.commit()
        connection.close()
        connection = None
        os.replace(temporary, database_path(root))
        (directory / "dirty").unlink(missing_ok=True)
        return len(stored_files)
    except (OSError, sqlite3.Error) as exc:
        if connection is not None:
            connection.rollback()
            connection.close()
        raise IndexUnavailableError(f"index rebuild failed: {exc}") from exc
    finally:
        if temporary.exists():
            temporary.unlink()


def all_item_rows(root: Path) -> list[sqlite3.Row]:
    try:
        connection = _connect(database_path(root))
        try:
            return list(connection.execute("SELECT * FROM documents WHERE kind='item' ORDER BY id"))
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise IndexUnavailableError(f"unable to query index: {exc}") from exc


def item_tags(root: Path) -> dict[str, set[str]]:
    try:
        connection = _connect(database_path(root))
        try:
            tags: dict[str, set[str]] = {}
            for row in connection.execute("SELECT document_id, tag FROM tags"):
                tags.setdefault(row["document_id"], set()).add(row["tag"])
            return tags
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise IndexUnavailableError(f"unable to query index tags: {exc}") from exc


def source_for_key(root: Path, key: tuple[str, str, str, str]) -> str | None:
    try:
        connection = _connect(database_path(root))
        try:
            row = connection.execute(
                """SELECT source_id FROM source_keys
                   WHERE provider=? AND namespace=? AND kind=? AND external_id=?""",
                key,
            ).fetchone()
            return row["source_id"] if row else None
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise IndexUnavailableError(f"unable to query Source identity: {exc}") from exc


def text_candidates(root: Path, terms: list[str]) -> dict[str, set[str]]:
    """Find literal OR matches through trigram FTS or short substring scans."""
    rows = all_item_rows(root)
    matches: dict[str, set[str]] = {}
    for term in terms:
        if len(term) >= 3:
            phrase = f'"{term.replace(chr(34), chr(34) * 2)}"'
            try:
                connection = _connect(database_path(root))
                try:
                    ids = {
                        row["document_id"]
                        for row in connection.execute(
                            "SELECT document_id FROM item_fts WHERE item_fts MATCH ?", (phrase,)
                        )
                    }
                finally:
                    connection.close()
            except sqlite3.Error as exc:
                raise IndexUnavailableError(f"FTS query failed: {exc}") from exc
            for row in rows:
                if row["id"] in ids and (
                    term in row["normalized_title"] or term in row["normalized_body"]
                ):
                    matches.setdefault(row["id"], set()).add(term)
        else:
            for row in rows:
                if term in row["normalized_title"] or term in row["normalized_body"]:
                    matches.setdefault(row["id"], set()).add(term)
    return matches


def json_mapping(value: str) -> dict[str, Any]:
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise IndexUnavailableError("indexed JSON attributes are invalid") from exc
    if type(decoded) is not dict:
        raise IndexUnavailableError("indexed attributes are not a mapping")
    return decoded
