"""Public create, update, history, Source identity, and reference behavior."""

from uuid import UUID

import pytest

from memnexia import (
    ConflictError,
    ExternalChangeError,
    ExternalRef,
    IndexUnavailableError,
    ItemInput,
    NotFoundError,
    Relation,
    SourceInput,
    SourceReference,
    Workspace,
    WorkspaceError,
)
from memnexia.storage import WorkspaceStorage


def body(statement: str = "Initial fictional statement.") -> str:
    return (
        f"## Statement\n{statement}\n\n"
        "## Scope\nA synthetic local fixture.\n\n"
        "## Limitations\nNo scientific conclusion.\n"
    )


def source_content(
    *, version: str = "snapshot-1", body_text: str = "Synthetic quote."
) -> SourceInput:
    return SourceInput(
        title="Fixture source",
        body=body_text,
        external_ref=ExternalRef(
            provider="synthetic",
            namespace="phase1-tests",
            kind="finding",
            id="finding-007",
            version=version,
            digest=f"external-{version}",
        ),
        attributes={"classification": "fictional"},
    )


def test_init_refuses_to_overwrite_and_open_requires_workspace(tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    (target / "keep.txt").write_text("preserve", encoding="utf-8")
    with pytest.raises(WorkspaceError):
        Workspace.init(target)
    assert (target / "keep.txt").read_text(encoding="utf-8") == "preserve"
    with pytest.raises(WorkspaceError):
        Workspace.open(tmp_path / "missing")


def test_read_rejects_noncanonical_ids_before_path_resolution(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    with pytest.raises(NotFoundError, match="invalid Knowledge Item ID"):
        workspace.read("ki_/../../outside")
    with pytest.raises(NotFoundError, match="must be a string"):
        workspace.read(1)
    with pytest.raises(NotFoundError, match="invalid Source ID"):
        workspace.read("src_not-a-uuid")


def test_create_source_reuses_external_identity_and_requires_explicit_update(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    created = workspace.create_source(source_content())
    repeated = workspace.create_source(source_content())
    assert repeated.id == created.id
    assert repeated.outcome == "unchanged"
    with pytest.raises(ConflictError, match="different content"):
        workspace.create_source(source_content(body_text="Different content."))
    with pytest.raises(ConflictError, match="explicit Source ID"):
        workspace.create_source(source_content(), id="src_00000000-0000-7000-8000-000000000001")


def test_source_identity_uses_canonical_scan_when_index_lookup_fails(tmp_path, monkeypatch):
    workspace = Workspace.init(tmp_path / "workspace")
    created = workspace.create_source(source_content())

    def fail_lookup(*args, **kwargs):
        raise IndexUnavailableError("injected source-key query failure")

    monkeypatch.setattr("memnexia.index.source_for_key", fail_lookup)
    repeated = workspace.create_source(source_content())

    assert repeated.id == created.id
    assert repeated.outcome == "unchanged"
    assert repeated.index_state == "stale"


def test_clean_source_index_avoids_markdown_scans_and_reports_missing_source(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_source(source_content())

    def fail_scan(self):
        raise AssertionError("clean Source lookup must not scan Markdown")

    monkeypatch.setattr(WorkspaceStorage, "scan_current", fail_scan)
    monkeypatch.setattr(WorkspaceStorage, "scan_current_sources", fail_scan)
    repeated = workspace.create_source(source_content())
    assert repeated.id == created.id
    assert repeated.outcome == "unchanged"

    (root / "sources" / f"{created.id}.md").unlink()
    with pytest.raises(ExternalChangeError, match="missing from canonical Markdown"):
        workspace.create_source(source_content())


def test_dirty_source_index_falls_back_to_source_scan_without_duplicates(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_source(source_content())
    (root / ".index" / "dirty").write_text("rebuild required\n", encoding="utf-8")
    original_scan = WorkspaceStorage.scan_current_sources
    scans = 0

    def track_source_scan(storage):
        nonlocal scans
        scans += 1
        return original_scan(storage)

    def fail_all_document_scan(self):
        raise AssertionError("Source lookup must not parse Items")

    monkeypatch.setattr(WorkspaceStorage, "scan_current", fail_all_document_scan)
    monkeypatch.setattr(WorkspaceStorage, "scan_current_sources", track_source_scan)
    repeated = workspace.create_source(source_content())

    assert repeated.id == created.id
    assert repeated.outcome == "unchanged"
    assert repeated.index_state == "stale"
    assert scans == 1
    assert len(list((root / "sources").glob("*.md"))) == 1


def test_revision_checksum_noop_and_history_preserve_original_bytes(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    initial = ItemInput(
        title="Before",
        body=body(),
        type="fictional_finding",
        tags=["fx-fixture"],
        attributes={"stage": 1, "verified": False},
    )
    created = workspace.create_item(initial)
    original_path = tmp_path / "workspace" / "items" / f"{created.id}.md"
    original_bytes = original_path.read_bytes()
    original_checksum = created.checksum

    changed = ItemInput(
        title="After",
        body=body("Revised fictional statement."),
        type="fictional_finding",
        tags=["fx-fixture", "revised"],
        attributes={"stage": 2, "verified": False},
    )
    updated = workspace.update_item(
        created.id,
        changed,
        expected_revision=created.revision,
        expected_checksum=created.checksum,
    )
    assert updated.outcome == "updated"
    assert updated.revision == 2
    history_path = tmp_path / "workspace" / "history" / "items" / created.id / "000001.md"
    assert history_path.read_bytes() == original_bytes

    old_read = workspace.read(created.id, revision=1)
    current_read = workspace.read(created.id)
    assert old_read.checksum == original_checksum
    assert old_read.content["title"] == "Before"
    assert "body" in old_read.content and "sections" not in old_read.content
    assert current_read.revision == 2
    assert current_read.content["title"] == "After"

    no_op = workspace.update_item(
        created.id,
        changed,
        expected_revision=2,
        expected_checksum=current_read.checksum,
    )
    assert no_op.outcome == "unchanged"
    assert no_op.revision == 2
    with pytest.raises(ConflictError, match="stale revision or checksum"):
        workspace.update_item(
            created.id,
            initial,
            expected_revision=1,
            expected_checksum=original_checksum,
        )
    assert workspace.read(created.id).revision == 2


def test_fixed_source_revision_and_item_relation_survive_source_update(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    source = workspace.create_source(source_content())
    target = workspace.create_item({"title": "Target", "body": body("Target statement.")})
    item = workspace.create_item(
        ItemInput(
            title="Linked",
            body=body("Linked statement."),
            source_refs=[SourceReference(id=source.id, revision=1, relation="supports")],
            relations=[Relation(type="related", target_id=target.id, target_revision=1)],
        )
    )
    current_source = workspace.read(source.id)
    update = source_content(version="snapshot-2", body_text="Updated synthetic quote.")
    revised_source = workspace.update_source(
        source.id,
        update,
        expected_revision=current_source.revision,
        expected_checksum=current_source.checksum,
    )
    assert revised_source.revision == 2
    assert workspace.read(source.id, revision=1).content["body"] == "Synthetic quote."
    item_read = workspace.read(item.id)
    assert item_read.content["source_refs"] == [
        {"id": source.id, "relation": "supports", "revision": 1}
    ]
    assert item_read.content["relations"][0]["target_id"] == target.id
    assert item_read.content["relations"][0]["target_revision"] == 1
    assert UUID(revised_source.id.removeprefix("src_")).version == 7
    source_overview = workspace.read(source.id, detail="overview")
    assert source_overview.content["external_ref"]["digest"] == "external-snapshot-2"
    assert "body" not in source_overview.content
    assert workspace.read(source.id, detail="full").content["body"] == "Updated synthetic quote."

    changed_key = source_content(version="snapshot-3")
    changed_key = changed_key.model_copy(
        update={"external_ref": changed_key.external_ref.model_copy(update={"id": "different-id"})}
    )
    with pytest.raises(ConflictError, match="identity cannot change"):
        workspace.update_source(
            source.id,
            changed_key,
            expected_revision=2,
            expected_checksum=revised_source.checksum,
        )


def test_synthetic_fx_like_and_nonfinancial_items_use_same_public_api(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    source = workspace.create_source(
        SourceInput(
            title="Fictional market snapshot",
            body="Synthetic fixture; no market data.",
            external_ref=ExternalRef(
                provider="synthetic",
                namespace="phase1-test",
                kind="finding",
                id="fictional-finding-001",
                version="fixture-v1",
                digest="synthetic-only",
            ),
        )
    )
    market_item = workspace.create_item(
        ItemInput(
            title="Fictional USD/JPY observation",
            type="market_finding",
            tags=["synthetic", "fx-like"],
            attributes={
                "evaluation_domain": "development",
                "interpretation_status": "PRELIMINARY",
                "oos_status": "NOT_EVALUATED",
            },
            source_refs=[{"id": source.id, "revision": 1, "relation": "context"}],
            body=body("A fictional USD/JPY fixture records no directional conclusion."),
        )
    )
    garden_item = workspace.create_item(
        ItemInput(
            title="Fictional garden note",
            type="garden_note",
            body=body("A synthetic rosemary observation."),
        )
    )

    assert [hit.id for hit in workspace.search("USD/JPY").items] == [market_item.id]
    garden = workspace.search("rosemary")
    assert [hit.id for hit in garden.items] == [garden_item.id]
    assert workspace.read(market_item.id).content["attributes"]["oos_status"] == "NOT_EVALUATED"
