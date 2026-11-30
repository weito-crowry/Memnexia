"""Public search/read behavior for normalized text, filters, and budgets."""

import pytest

from memnexia import InputError, ItemInput, Workspace


def item_body(statement: str, notes: list[str] | None = None) -> str:
    body = (
        f"## Statement\n{statement}\n\n"
        "## Scope\nSynthetic retrieval fixture.\n\n"
        "## Limitations\nNo external or scientific claim.\n"
    )
    return body + "\n".join(f"\n## Notes\n{note}" for note in notes or [])


def stable_id(number: int) -> str:
    return f"ki_00000000-0000-7000-8000-{number:012x}"


def add_item(
    workspace: Workspace,
    number: int,
    *,
    title: str,
    statement: str,
    tags: list[str] | None = None,
    attributes: dict[str, object] | None = None,
    notes: list[str] | None = None,
) -> str:
    result = workspace.create_item(
        ItemInput(
            title=title,
            body=item_body(statement, notes),
            tags=tags or [],
            attributes=attributes or {},
        ),
        id=stable_id(number),
    )
    return result.id


def test_unicode_short_terms_literal_punctuation_and_exact_id(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    first = add_item(
        workspace,
        1,
        title="ABC",
        statement='日本語検索 a"b C++ Straße',
    )
    second = add_item(
        workspace,
        2,
        title="Other",
        statement="日本語の別記述 abc STRASSE",
    )

    normalized = workspace.search("ＡＢＣ")
    assert [hit.id for hit in normalized.items] == [first, second]
    assert normalized.items[0].matched_terms == ["abc"]
    assert [hit.id for hit in workspace.search("日").items] == [first, second]
    assert [hit.id for hit in workspace.search("日本").items] == [first, second]
    assert [hit.id for hit in workspace.search('a"b').items] == [first]
    assert [hit.id for hit in workspace.search("c++").items] == [first]
    assert [hit.id for hit in workspace.search("STRASSE").items] == [first, second]
    assert [hit.id for hit in workspace.search(first).items] == [first]
    assert [hit.id for hit in workspace.search("missing 日本語").items] == [first, second]
    assert workspace.search("absent").items == []
    with pytest.raises(InputError, match="NUL"):
        workspace.search("invalid\0query")


def test_filters_apply_before_limit_and_preferred_is_typed_and_stable(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    lower = add_item(
        workspace,
        1,
        title="Lower ID",
        statement="Shared fixture.",
        tags=["common", "selected"],
        attributes={"score": 2, "flag": False},
    )
    preferred = add_item(
        workspace,
        2,
        title="Preferred",
        statement="Shared fixture.",
        tags=["common", "selected"],
        attributes={"score": 2, "flag": True},
    )
    numeric = add_item(
        workspace,
        3,
        title="Numeric flag",
        statement="Shared fixture.",
        tags=["common", "selected"],
        attributes={"score": 2, "flag": 1},
    )
    add_item(
        workspace,
        4,
        title="Filtered out",
        statement="Shared fixture.",
        tags=["common"],
        attributes={"score": 2, "flag": True},
    )

    result = workspace.search(
        filters={"tags": ["common", "selected"], "attributes.score": 2},
        preferred={"attributes.flag": True},
        limit=1,
    )
    assert [hit.id for hit in result.items] == [preferred]
    assert result.retrieval.total_matches == 3
    assert result.retrieval.omitted_count == 2
    assert [hit.id for hit in workspace.search(filters={"attributes.flag": 1}).items] == [numeric]
    assert [hit.id for hit in workspace.search().items] == [lower, preferred, numeric, stable_id(4)]
    with pytest.raises(InputError, match="unsupported filters key"):
        workspace.search(filters={"unknown": "value"})


def test_read_sections_keep_reserved_sections_and_report_missing_names(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    identifier = add_item(
        workspace,
        1,
        title="Sections",
        statement="Required statement.",
        notes=["First note.", "Second note."],
    )

    result = workspace.read(identifier, detail="sections", sections=["Notes", "Missing"])
    assert result.actual_detail == "sections"
    assert result.content["sections"]["Statement"] == "Required statement."
    assert result.content["sections"]["Notes"] == ["First note.", "Second note."]
    assert result.missing_sections == ["Missing"]
    assert "body" not in result.content
    with pytest.raises(InputError, match="nonempty list"):
        workspace.read(identifier, detail="sections")


def test_read_and_search_budget_downgrade_and_too_small_result(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    identifier = add_item(
        workspace,
        1,
        title="Budget fixture",
        statement="Needle " + ("long required context. " * 400),
    )

    small_read = workspace.read(identifier, detail="full", max_tokens=1)
    assert small_read.status == "error"
    assert small_read.error.code == "budget_too_small"
    reference = workspace.read(identifier, detail="reference")
    assert reference.budget.count_method == "utf8_bytes_div3"
    limited_read = workspace.read(
        identifier,
        detail="full",
        max_tokens=reference.budget.estimated_tokens + 20,
    )
    assert limited_read.status == "ok"
    assert limited_read.actual_detail == "reference"
    assert limited_read.budget.limited is True
    assert limited_read.budget.estimated_tokens <= limited_read.budget.max_tokens

    small_search = workspace.search("Needle", max_tokens=1)
    assert small_search.status == "error"
    assert small_search.error.code == "budget_too_small"
    assert small_search.retrieval.index_state == "current"
    limited_search = workspace.search("Needle", max_tokens=300)
    assert limited_search.status == "ok"
    assert limited_search.items[0].detail == "reference"
    assert limited_search.budget.estimated_tokens <= limited_search.budget.max_tokens

    empty_search = workspace.search("absent-token", max_tokens=1)
    assert empty_search.status == "ok"
    assert empty_search.items == []
    assert empty_search.retrieval.total_matches == 0
    assert empty_search.retrieval.index_state == "current"
    assert empty_search.budget.limited is True


def test_search_keeps_lower_overview_when_only_it_fits_with_top_reference(tmp_path):
    workspace = Workspace.init(tmp_path / "workspace")
    top = add_item(
        workspace,
        1,
        title="shared",
        statement="shared " + "long-context " * 140,
    )
    lower = add_item(
        workspace,
        2,
        title="lower",
        statement="shared small fixture.",
    )

    result = workspace.search("shared", limit=2, max_tokens=900)

    assert result.status == "ok"
    assert [(hit.id, hit.detail) for hit in result.items] == [
        (top, "reference"),
        (lower, "overview"),
    ]
    assert result.budget.estimated_tokens <= result.budget.max_tokens
