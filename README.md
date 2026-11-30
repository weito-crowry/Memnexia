# Memnexia

External Knowledge & Memory Engine for LLMs

Memnexiaは、LLMがTool経由で外部知識を能動的に探索し、必要な粒度・予算で取得するための汎用知識エンジンです。Markdownを知識の正本、SQLiteを再構築可能な検索索引とします。

## 開発状況

Phase 1では、Knowledge ItemとSourceのMarkdown正本、改訂履歴、SQLite検索索引、検索・取得APIを実装しています。

FX-LLMを最初の利用者としますが、本体はFX-LLMに依存しません。科学的評価・研究結果の正本・研究権限は利用側に残します。

## 最小利用例

次の例は架空の内容で、OSの一時ディレクトリにWorkspaceを作成します。開発環境は[開発手順](docs/development.md)を参照してください。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from memnexia import ExternalRef, ItemInput, SourceInput, Workspace


def item_body(statement: str) -> str:
    return (
        f"## Statement\n{statement}\n\n"
        "## Scope\nA fictional local example.\n\n"
        "## Limitations\nThis is not a scientific assessment.\n"
    )


with TemporaryDirectory(prefix="memnexia-example-") as temporary:
    root = Path(temporary) / "workspace"
    with Workspace.init(root) as workspace:
        source = workspace.create_source(
            SourceInput(
                title="Fictional rainfall note",
                body="Synthetic example only.",
                external_ref=ExternalRef(
                    provider="example",
                    namespace="readme",
                    kind="note",
                    id="rainfall-1",
                    version="v1",
                    digest="synthetic-v1",
                ),
            )
        )
        item = workspace.create_item(
            ItemInput(
                title="Fictional rainfall observation",
                body=item_body("The synthetic fixture mentions rainfall."),
                attributes={"fixture": True},
                source_refs=[{"id": source.id, "revision": source.revision}],
            )
        )

        matches = workspace.search("rainfall")
        current = workspace.read(item.id)
        updated = workspace.update_item(
            item.id,
            ItemInput(
                title="Revised fictional rainfall observation",
                body=item_body("The synthetic fixture was revised."),
                attributes={"fixture": True},
                source_refs=[{"id": source.id, "revision": source.revision}],
            ),
            expected_revision=current.revision,
            expected_checksum=current.checksum,
        )
        previous = workspace.read(item.id, revision=1)

        (root / ".index" / "knowledge.sqlite3").unlink()
        rebuilt = workspace.rebuild_index()
        after_rebuild = workspace.search("revised")

        print(matches.items[0].id, updated.revision, previous.revision)
        print(rebuilt.documents, after_rebuild.items[0].title)

## 現在の範囲

CoreはSQLite FTS5 trigramと型付きメタデータ条件を使うローカル検索を提供します。意味検索、LLM抽出、FX-LLM Adapter、CLI/APIサーバー、削除、複数書込主体は含みません。検索の予算値はJSON UTF-8 bytesから算出する概算です。

## 文書

- [基本設計](docs/design/README.md)
- [開発指示](AGENTS.md)

## ライセンス

[MIT License](LICENSE) を採用します。利用側の研究データ・Knowledge Workspaceの内容には自動適用されません。
