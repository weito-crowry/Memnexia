"""Public document validation and canonical Markdown behavior."""

from uuid import UUID, uuid7

import pytest

from memnexia import (
    DocumentError,
    ExternalRef,
    InputError,
    ItemInput,
    SourceInput,
    UnsupportedSchemaError,
    Workspace,
)


def item_body(statement: str = "A fictional statement.") -> str:
    return (
        f"## Statement\n{statement}\n\n"
        "## Scope\nA small fictional fixture.\n\n"
        "## Limitations\nNot a scientific assessment.\n"
    )


def source_input() -> SourceInput:
    return SourceInput(
        title="架空の出典",
        body="許可済みの架空スナップショット。",
        external_ref=ExternalRef(
            provider="fixture",
            namespace="local-test",
            kind="record",
            id="record-1",
            version="v1",
            digest="external-digest-v1",
        ),
        attributes={"approved": True, "rank": 2},
    )


def test_public_inputs_create_uuid7_utf8_frontmatter_and_json_attributes(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    source = workspace.create_source(source_input())
    item = workspace.create_item(
        ItemInput(
            title="架空の記憶",
            body=item_body() + "\n## Notes\n見出しは日本語です。\n",
            type="fixture_finding",
            tags=["fixture", "jp"],
            attributes={"nested": {"flag": True, "score": 1.25}, "nullable": None},
            source_refs=[{"id": source.id, "revision": 1, "relation": "context"}],
        )
    )

    assert UUID(item.id.removeprefix("ki_")).version == 7
    path = tmp_path / "workspace" / "items" / f"{item.id}.md"
    raw = path.read_bytes()
    assert raw.startswith(b"---\n")
    assert "架空の記憶" in raw.decode("utf-8")
    assert "created_at: '" in raw.decode("utf-8") or 'created_at: "' in raw.decode("utf-8")
    readback = workspace.read(item.id)
    assert readback.status == "ok"
    assert readback.checksum == item.checksum
    assert readback.content["attributes"] == {
        "nested": {"flag": True, "score": 1.25},
        "nullable": None,
    }
    assert "## Statement\nA fictional statement." in readback.content["body"]
    assert readback.content["source_refs"][0]["revision"] == 1


def test_uuid7_explicit_id_is_idempotent_and_unknown_input_fields_are_rejected(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    identifier = f"ki_{uuid7()}"
    content = {"title": "Explicit", "body": item_body()}
    created = workspace.create_item(content, id=identifier)
    repeated = workspace.create_item(content, id=identifier)
    assert repeated.id == created.id
    assert repeated.revision == 1
    assert repeated.outcome == "unchanged"
    with pytest.raises(InputError):
        workspace.create_item({**content, "unknown_top_level": "not silently discarded"})


def test_reserved_sections_are_top_level_unique_and_not_fence_contents(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    body = item_body() + "\n```markdown\n## Statement\nnot a section\n```\n"
    created = workspace.create_item({"title": "Fences", "body": body})
    assert workspace.read(created.id).status == "ok"

    duplicate = item_body() + "\n## Statement\nsecond statement\n"
    with pytest.raises(DocumentError, match="appears more than once"):
        workspace.create_item({"title": "Duplicate", "body": duplicate})
    with pytest.raises(DocumentError, match="Scope"):
        workspace.create_item(
            {"title": "Missing Scope", "body": "## Statement\nClaim\n\n## Limitations\nNone\n"}
        )


def test_setext_sections_exclude_underline_and_preserve_unicode_separator(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    body = (
        "Statement\n---------\nA valid statement.\n\n"
        "Scope\n-----\nSynthetic scope.\n\n"
        "Limitations\n-----------\nNo external data.\n\n"
        "Notes\n-----\nfirst\u2028second\n"
    )
    created = workspace.create_item({"title": "Setext headings", "body": body})

    result = workspace.read(created.id, detail="sections", sections=["Notes"])
    assert result.content["sections"] == {
        "Statement": "A valid statement.",
        "Scope": "Synthetic scope.",
        "Limitations": "No external data.",
        "Notes": ["first\u2028second"],
    }
    assert workspace.read(created.id).content["body"] == body

    empty_statement = (
        "Statement\n---------\n\nScope\n-----\nA scope.\n\nLimitations\n-----------\nNone.\n"
    )
    with pytest.raises(DocumentError, match="Statement"):
        workspace.create_item({"title": "Empty setext statement", "body": empty_statement})


def test_unknown_schema_duplicate_yaml_and_unknown_frontmatter_are_reported(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    created = workspace.create_item({"title": "Canonical", "body": item_body()})
    path = tmp_path / "workspace" / "items" / f"{created.id}.md"
    original = path.read_text(encoding="utf-8")

    path.write_text(original.replace("schema_version: 1", "schema_version: 2", 1), encoding="utf-8")
    with pytest.raises(UnsupportedSchemaError):
        workspace.read(created.id)

    path.write_text(
        original.replace("title: Canonical", "title: Canonical\nunknown: true", 1), encoding="utf-8"
    )
    with pytest.raises(DocumentError, match="extra_forbidden"):
        workspace.read(created.id)

    path.write_text(
        original.replace("title: Canonical", "title: Canonical\nbody: ignored", 1),
        encoding="utf-8",
    )
    with pytest.raises(DocumentError, match="body belongs after"):
        workspace.read(created.id)

    path.write_text(
        original.replace("title: Canonical", "title: Canonical\ntitle: Duplicate", 1),
        encoding="utf-8",
    )
    with pytest.raises(DocumentError, match="duplicate key"):
        workspace.read(created.id)
