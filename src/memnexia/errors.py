"""Errors raised by the Memnexia core."""


class MemnexiaError(Exception):
    """Base class for expected core errors."""

    code = "memnexia_error"


class InputError(MemnexiaError):
    """An input does not meet the public data contract."""

    code = "invalid_input"


class DocumentError(MemnexiaError):
    """A canonical Markdown document is invalid or unsupported."""

    code = "invalid_document"


class UnsupportedSchemaError(DocumentError):
    """A document uses a schema version this core cannot read."""

    code = "unsupported_schema"


class NotFoundError(MemnexiaError):
    """A requested document or revision does not exist."""

    code = "not_found"


class ConflictError(MemnexiaError):
    """A write conflicts with the current canonical document."""

    code = "conflict"


class ExternalChangeError(ConflictError):
    """A known same-revision external edit conflicts with the index."""

    code = "external_change"


class ReferentialIntegrityError(DocumentError):
    """A fixed source reference or item relation cannot be resolved."""

    code = "invalid_reference"


class WorkspaceError(MemnexiaError):
    """The requested workspace cannot be opened or initialized."""

    code = "workspace_error"


class IndexUnavailableError(MemnexiaError):
    """The derived search index cannot be used or rebuilt."""

    code = "index_unavailable"


class BudgetTooSmallError(MemnexiaError):
    """The minimum reference representation exceeds the requested budget."""

    code = "budget_too_small"
