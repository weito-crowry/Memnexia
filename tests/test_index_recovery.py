"""Index reconstruction, canonical reads, and dirty-write recovery."""

import sqlite3

import pytest

from memnexia import ConflictError, ExternalChangeError, ItemInput, Workspace, WorkspaceError
from memnexia.index import DATABASE_NAME
from memnexia.storage import WorkspaceStorage


def body(statement: str) -> str:
    return (
        f"## Statement\n{statement}\n\n"
        "## Scope\nSynthetic recovery fixture.\n\n"
        "## Limitations\nNo external data.\n"
    )


def item_input(statement: str) -> ItemInput:
    return ItemInput(title="Recovery fixture", body=body(statement), tags=["recovery"])


def test_deleted_index_rebuilds_from_markdown_and_keeps_history(tmp_path):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_item(item_input("Original statement."))
    current = workspace.read(created.id)
    workspace.update_item(
        created.id,
        item_input("Revised statement."),
        expected_revision=current.revision,
        expected_checksum=current.checksum,
    )
    workspace.close()

    database = root / ".index" / DATABASE_NAME
    database.unlink()
    assert (root / "items" / f"{created.id}.md").is_file()
    assert (root / "history" / "items" / created.id / "000001.md").is_file()

    reopened = Workspace.open(root)
    assert reopened.index_state == "stale"
    result = reopened.search("Revised")
    assert result.status == "ok"
    assert [hit.id for hit in result.items] == [created.id]
    assert reopened.index_state == "current"
    assert (
        "## Statement\nOriginal statement." in reopened.read(created.id, revision=1).content["body"]
    )


def test_failed_index_update_keeps_saved_revision_and_search_repairs(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_item(item_input("Original statement."))
    original = workspace.read(created.id)

    def fail_upsert(*args, **kwargs):
        raise sqlite3.OperationalError("injected index failure")

    monkeypatch.setattr("memnexia.index.upsert", fail_upsert)
    updated = workspace.update_item(
        created.id,
        item_input("Recovered statement."),
        expected_revision=original.revision,
        expected_checksum=original.checksum,
    )
    assert updated.revision == 2
    assert updated.index_state == "stale"
    assert "## Statement\nRecovered statement." in workspace.read(created.id).content["body"]
    assert (root / ".index" / "dirty").exists()

    monkeypatch.undo()
    result = workspace.search("Recovered")
    assert result.status == "ok"
    assert [hit.id for hit in result.items] == [created.id]
    assert workspace.index_state == "current"
    assert not (root / ".index" / "dirty").exists()
    with pytest.raises(ConflictError, match="stale revision or checksum"):
        workspace.update_item(
            created.id,
            item_input("Must not duplicate."),
            expected_revision=1,
            expected_checksum=original.checksum,
        )


def test_history_saved_before_interruption_is_reused_on_retry(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_item(item_input("Before interruption."))
    original = workspace.read(created.id)

    def fail_replace(*args, **kwargs):
        raise OSError("injected failure before replace")

    with monkeypatch.context() as patcher:
        patcher.setattr(WorkspaceStorage, "write_current", fail_replace)
        with pytest.raises(WorkspaceError, match="injected failure"):
            workspace.update_item(
                created.id,
                item_input("After interruption."),
                expected_revision=1,
                expected_checksum=original.checksum,
            )
    history = root / "history" / "items" / created.id / "000001.md"
    assert history.read_bytes() == (root / "items" / f"{created.id}.md").read_bytes()
    assert workspace.index_state == "stale"

    retried = workspace.update_item(
        created.id,
        item_input("After interruption."),
        expected_revision=1,
        expected_checksum=original.checksum,
    )
    assert retried.revision == 2
    assert workspace.read(created.id, revision=1).checksum == original.checksum


def test_same_revision_external_edit_is_readable_but_not_reindexed(tmp_path):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_item(item_input("Canonical statement."))
    workspace.close()
    path = root / "items" / f"{created.id}.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("Canonical statement.", "External statement."),
        encoding="utf-8",
        newline="\n",
    )

    reopened = Workspace.open(root)
    assert reopened.index_state == "stale"
    assert "same-revision checksum changed" in " ".join(reopened.diagnostics)
    assert "## Statement\nExternal statement." in reopened.read(created.id).content["body"]
    result = reopened.search("External")
    assert result.status == "error"
    assert result.error.code == "external_change"
    with pytest.raises(ExternalChangeError, match="same-revision checksum changed"):
        reopened.rebuild_index()


def test_candidate_checksum_is_checked_against_markdown(tmp_path):
    root = tmp_path / "workspace"
    workspace = Workspace.init(root)
    created = workspace.create_item(item_input("Indexed phrase."))
    path = root / "items" / f"{created.id}.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("Indexed phrase.", "Changed phrase."),
        encoding="utf-8",
        newline="\n",
    )
    result = workspace.search("Indexed")
    assert result.status == "error"
    assert result.error.code == "external_change"
    assert "## Statement\nChanged phrase." in workspace.read(created.id).content["body"]
