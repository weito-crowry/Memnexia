"""Canonical Markdown paths, checksums, revisions, and atomic file writes."""

import hashlib
import os
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from memnexia.errors import (
    ConflictError,
    DocumentError,
    NotFoundError,
    ReferentialIntegrityError,
)
from memnexia.markdown import parse_document
from memnexia.models import ItemDocument, SourceDocument, StoredDocument, validate_id

Kind = Literal["item", "source"]


@dataclass(frozen=True)
class StoredFile:
    """A parsed canonical file with its original bytes and checksum."""

    document: StoredDocument
    raw: bytes
    checksum: str
    path: Path
    relative_path: str
    is_current: bool


def sha256(data: bytes) -> str:
    """Return a lowercase SHA-256 digest of the exact bytes."""
    return hashlib.sha256(data).hexdigest()


def new_id(kind: Kind) -> str:
    """Generate the required prefixed UUIDv7 identifier."""
    return f"{'ki' if kind == 'item' else 'src'}_{uuid.uuid7()}"


def utc_timestamp() -> str:
    """Return a quoted-on-write UTC RFC3339 timestamp value."""
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def kind_from_id(identifier: str) -> Kind:
    if type(identifier) is not str:
        raise NotFoundError("document ID must be a string")
    if identifier.startswith("ki_"):
        try:
            validate_id(identifier, "ki")
        except ValueError as exc:
            raise NotFoundError(f"invalid Knowledge Item ID: {identifier!r}") from exc
        return "item"
    if identifier.startswith("src_"):
        try:
            validate_id(identifier, "src")
        except ValueError as exc:
            raise NotFoundError(f"invalid Source ID: {identifier!r}") from exc
        return "source"
    raise NotFoundError(f"unknown document ID prefix: {identifier!r}")


class WorkspaceStorage:
    """Resolve current/history files and write canonical document bytes."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def current_path(self, kind: Kind, identifier: str) -> Path:
        directory = "items" if kind == "item" else "sources"
        return self.root / directory / f"{identifier}.md"

    def history_path(self, kind: Kind, identifier: str, revision: int) -> Path:
        directory = "items" if kind == "item" else "sources"
        return self.root / "history" / directory / identifier / f"{revision:06d}.md"

    def _stored_file(self, path: Path, kind: Kind, current: bool) -> StoredFile:
        raw = path.read_bytes()
        document = parse_document(raw, kind)
        if current:
            if path.stem != document.id:
                raise DocumentError(f"filename ID does not match document ID: {path}")
        else:
            if path.parent.name != document.id or not path.stem.isdigit():
                raise DocumentError(f"history path does not match document ID: {path}")
            if document.revision != int(path.stem):
                raise DocumentError(f"history filename revision does not match {path}")
        return StoredFile(
            document=document,
            raw=raw,
            checksum=sha256(raw),
            path=path,
            relative_path=path.relative_to(self.root).as_posix(),
            is_current=current,
        )

    def read(self, identifier: str, revision: int | None = None) -> StoredFile:
        """Read a current or historical version, detecting conflicting duplicates."""
        kind = kind_from_id(identifier)
        current_path = self.current_path(kind, identifier)
        current: StoredFile | None = None
        if current_path.exists():
            current = self._stored_file(current_path, kind, True)
        if revision is None:
            if current is None:
                raise NotFoundError(f"document {identifier!r} does not exist")
            return current
        if type(revision) is not int or revision < 1:
            raise DocumentError("revision must be a positive integer")
        if current is not None and current.document.revision == revision:
            history_path = self.history_path(kind, identifier, revision)
            if history_path.exists() and history_path.read_bytes() != current.raw:
                raise ConflictError(
                    f"current and history bytes differ for {identifier} revision {revision}"
                )
            return current
        history_path = self.history_path(kind, identifier, revision)
        if not history_path.exists():
            raise NotFoundError(f"document {identifier!r} revision {revision} does not exist")
        return self._stored_file(history_path, kind, False)

    def read_history_bytes(self, kind: Kind, identifier: str, revision: int) -> bytes | None:
        path = self.history_path(kind, identifier, revision)
        return path.read_bytes() if path.exists() else None

    def scan_current(self) -> list[StoredFile]:
        """Read all current Items and Sources in stable ID order."""
        files = []
        locations: tuple[tuple[Kind, str], ...] = (("item", "items"), ("source", "sources"))
        for kind, directory in locations:
            for path in sorted((self.root / directory).glob("*.md")):
                stored = self._stored_file(path, kind, True)
                expected_prefix = "ki_" if kind == "item" else "src_"
                if not stored.document.id.startswith(expected_prefix):
                    raise DocumentError(f"document kind does not match its path: {path}")
                files.append(stored)
        return sorted(files, key=lambda stored: stored.document.id)

    def scan_current_sources(self) -> list[StoredFile]:
        """Read current Sources only, for external-key lookup without parsing Items."""
        files = []
        for path in sorted((self.root / "sources").glob("*.md")):
            stored = self._stored_file(path, "source", True)
            files.append(stored)
        return files

    def has_any_version(self, kind: Kind, identifier: str) -> bool:
        if self.current_path(kind, identifier).exists():
            return True
        history_directory = self.history_path(kind, identifier, 1).parent
        return history_directory.exists() and any(history_directory.glob("*.md"))

    def validate_references(self, document: ItemDocument) -> None:
        for reference in document.source_refs:
            try:
                target = self.read(reference.id, reference.revision)
            except NotFoundError as exc:
                raise ReferentialIntegrityError(
                    f"source reference {reference.id} revision {reference.revision} does not exist"
                ) from exc
            if not isinstance(target.document, SourceDocument):
                raise ReferentialIntegrityError(f"{reference.id} is not a Source")
        for relation in document.relations:
            try:
                target = self.read(relation.target_id, relation.target_revision)
            except NotFoundError as exc:
                raise ReferentialIntegrityError(
                    f"relation target {relation.target_id} does not exist"
                ) from exc
            if not isinstance(target.document, ItemDocument):
                raise ReferentialIntegrityError(f"{relation.target_id} is not an Item")

    def save_history(self, stored: StoredFile) -> None:
        path = self.history_path(
            "item" if isinstance(stored.document, ItemDocument) else "source",
            stored.document.id,
            stored.document.revision,
        )
        if path.exists():
            if path.read_bytes() != stored.raw:
                raise ConflictError(f"history revision already contains different bytes: {path}")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, stored.raw, replace=False)

    def write_current(self, document: StoredDocument, raw: bytes, *, create: bool) -> None:
        kind: Kind = "item" if isinstance(document, ItemDocument) else "source"
        path = self.current_path(kind, document.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, raw, replace=not create)

    def mark_dirty(self) -> bool:
        """Create and fsync the dirty marker; return whether it already existed."""
        path = self.root / ".index" / "dirty"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            return True
        with os.fdopen(descriptor, "wb") as marker:
            marker.write(b"rebuild required\n")
            marker.flush()
            os.fsync(marker.fileno())
        return False

    def clear_dirty(self) -> None:
        (self.root / ".index" / "dirty").unlink(missing_ok=True)


def atomic_write(path: Path, data: bytes, *, replace: bool) -> None:
    """Write and fsync a same-directory temporary file before replacement."""
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if not replace and path.exists():
            raise ConflictError(f"refusing to replace existing file: {path}")
        if replace:
            os.replace(temporary, path)
        else:
            os.rename(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
