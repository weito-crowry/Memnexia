"""UTF-8 YAML-front-matter Markdown parsing and serialization."""

from copy import deepcopy
from typing import Any, Literal

import yaml
from markdown_it import MarkdownIt
from pydantic import ValidationError
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode
from yaml.resolver import BaseResolver

from memnexia.errors import DocumentError, UnsupportedSchemaError
from memnexia.models import ItemDocument, SourceDocument, StoredDocument

RESERVED_SECTIONS = ("Statement", "Scope", "Limitations", "Open Questions")
_MARKDOWN = MarkdownIt("commonmark")


class _FrontMatterLoader(yaml.SafeLoader):
    """Safe YAML loader with duplicate-key rejection and no timestamp coercion."""

    yaml_implicit_resolvers = deepcopy(yaml.SafeLoader.yaml_implicit_resolvers)


for _key, _resolvers in _FrontMatterLoader.yaml_implicit_resolvers.items():
    _FrontMatterLoader.yaml_implicit_resolvers[_key] = [
        (_tag, _pattern) for _tag, _pattern in _resolvers if _tag != "tag:yaml.org,2002:timestamp"
    ]


def _construct_mapping(
    loader: _FrontMatterLoader, node: MappingNode, deep: bool = False
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "unhashable key",
                key_node.start_mark,
            ) from exc
        if duplicate:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_FrontMatterLoader.add_constructor(BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def normalize_newlines(value: str) -> str:
    """Normalize Markdown line endings for comparison and new writes."""
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _heading_name(inline: Any) -> str:
    children = inline.children or []
    pieces = []
    for child in children:
        if child.type in {"text", "code_inline", "html_inline", "image"}:
            pieces.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            pieces.append(" ")
    return " ".join("".join(pieces).split())


def extract_sections(body: str) -> list[tuple[str, str]]:
    """Return top-level H2 names and their raw Markdown body in document order."""
    normalized = normalize_newlines(body)
    lines = normalized.split("\n")
    headings: list[tuple[int, int, str]] = []
    tokens = _MARKDOWN.parse(normalized)
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.tag != "h2" or token.level != 0:
            continue
        inline = tokens[index + 1]
        if inline.type == "inline" and token.map is not None:
            headings.append((token.map[0], token.map[1], _heading_name(inline)))

    sections = []
    for index, (_, heading_end, name) in enumerate(headings):
        section_end = headings[index + 1][0] if index + 1 < len(headings) else len(lines)
        section_body = "\n".join(lines[heading_end:section_end]).strip()
        sections.append((name, section_body))
    return sections


def validate_item_body(body: str) -> None:
    """Enforce required unique reservation sections on top-level H2 headings."""
    found: dict[str, list[str]] = {}
    for name, section_body in extract_sections(body):
        if name in RESERVED_SECTIONS:
            found.setdefault(name, []).append(section_body)
    for name, values in found.items():
        if len(values) > 1:
            raise DocumentError(f"reserved section {name!r} appears more than once")
    for name in RESERVED_SECTIONS[:3]:
        values = found.get(name, [])
        if not values or not values[0]:
            raise DocumentError(f"required section {name!r} must have nonempty content")


def serialize_document(document: StoredDocument) -> bytes:
    """Serialize a validated document as UTF-8 YAML-front-matter Markdown."""
    if isinstance(document, ItemDocument):
        validate_item_body(document.body)
    metadata = document.model_dump(mode="json", exclude={"body"})
    try:
        front_matter = yaml.safe_dump(
            metadata,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
            width=1_000_000,
        )
    except yaml.YAMLError as exc:
        raise DocumentError(f"unable to serialize front matter: {exc}") from exc
    text = f"---\n{front_matter}---\n\n{normalize_newlines(document.body)}"
    return text.encode("utf-8")


def parse_document(raw: bytes, kind: Literal["item", "source"]) -> StoredDocument:
    """Parse a canonical Markdown file without changing its source bytes."""
    try:
        text = normalize_newlines(raw.decode("utf-8", errors="strict"))
    except UnicodeDecodeError as exc:
        raise DocumentError("document is not valid UTF-8") from exc
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\n") != "---":
        raise DocumentError("document must start with YAML front matter")
    closing = next(
        (index for index in range(1, len(lines)) if lines[index].rstrip("\n") == "---"),
        None,
    )
    if closing is None:
        raise DocumentError("YAML front matter has no closing delimiter")
    yaml_text = "".join(lines[1:closing])
    body = "".join(lines[closing + 1 :])
    if body.startswith("\n"):
        body = body[1:]
    try:
        metadata = yaml.load(yaml_text, Loader=_FrontMatterLoader)
    except yaml.YAMLError as exc:
        raise DocumentError(f"invalid YAML front matter: {exc}") from exc
    if type(metadata) is not dict or any(type(key) is not str for key in metadata):
        raise DocumentError("front matter must be a string-keyed mapping")
    if "body" in metadata:
        raise DocumentError("body belongs after the front-matter delimiter, not in metadata")
    schema_version = metadata.get("schema_version")
    if type(schema_version) is not int:
        raise DocumentError("schema_version must be an integer")
    if schema_version != 1:
        raise UnsupportedSchemaError(f"schema_version {schema_version} is not supported")
    metadata["body"] = body
    model = ItemDocument if kind == "item" else SourceDocument
    try:
        document = model.model_validate(metadata)
    except ValidationError as exc:
        raise DocumentError(f"invalid {kind} metadata: {exc}") from exc
    if isinstance(document, ItemDocument):
        validate_item_body(document.body)
    return document
