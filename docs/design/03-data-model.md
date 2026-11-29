# 03 データモデル・保存仕様

## 論理モデル

| オブジェクト | 意味 |
|---|---|
| Knowledge Item | 独立した知識の主張。適用条件・根拠・制約付き |
| Article | ある観点から複数のItemを編集・説明する文書 |
| Source | 外部原情報の識別・版・出典情報と許可済みスナップショット |
| Relation | 型付きの知識間関係。向き・対象・必要な根拠を保持 |
| Taxonomy | 分類ノードと所属関係。物理配置と独立 |
| Revision | 文書の特定版を識別。旧版を参照可能 |

ArticleとItemは多対多。ItemとSourceも多対多。Sourceへのリンクは支持・反証・文脈等を区別する。RelationとSourceRefを混同しない。各Itemに適用条件と評価状態を保持し、Articleの要約で失わない。統計値は原則Source単位。異なる研究の標本数や効果量を自動合算しない。

## 正本・索引

Markdown＋YAML front matterを知識正本とする。Profile/Schema等の構成ファイルはYAML/JSONでもよい。SQLiteは派生索引のみ。検索索引やベクトルを失っても知識本文・出典・関係・版が失われないこと。全文・タグ・属性・参照・見出し位置を投影する。本文の検索用コピーを保持しても第二の正本としない。

```
workspace/
  items/
  articles/
  sources/
  taxonomies/       # 後続で拡張
  profiles/
  schemas/
  history/
  .index/knowledge.sqlite3
```

ファイル名は永続IDとする案。ID生成方式は未確定。ファイルパス、タイトル、分類は識別子と分離する。

## Item例（架空）

```markdown
---
id: K-example
revision: 1
schema_version: 1
type: market_finding
title: 低ボラティリティ時の平均回帰
status: active
tags: [mean_reversion, volatility]
attributes:
  instrument: USDJPY
  timeframe: M5
  evaluation_domain: development
  assessment: INCONCLUSIVE
  oos_status: NOT_EVALUATED
source_refs:
  - id: S-example
    revision: 1
    relation: context
relations: []
---
# 低ボラティリティ時の平均回帰
## Statement
指定条件で検証したが、方向性は確定していない。
## Scope
USDJPY M5。実験仕様で定めた低ボラティリティ条件。
## Limitations
独立OOS、取引コスト控除後の収益性は未評価。
## Open Questions
他の市場環境で再現するか。
```

Abstract/Overviewは必須の独立文書とせず、短い保存済み要約や決定論的なビューから始める。要約を保存する場合は生成元Revisionとの対応を保持する。Sectionは見出しから索引化する。

Sourceにはprovider、外部型、識別子、版・digest（利用元が提供する場合）、開示許可済み情報、出典解決情報を保持する。FX-LLMの実際の参照契約へのマッピングは未確認。仮の属性名を正式契約としない。

## 書き込み・改訂

初期は単一書き込み主体。APIでexpected_revisionとchecksumを確認し、一文書単位で旧版を保持し、同一ファイルシステム上の一時ファイルから置換する。索引更新は正本保存後。失敗時は索引を再構築できるようにする。複数ファイルへの原子的トランザクションは一般的なファイル置換では保証できない。初期は一文書単位の冪等操作と明示的な再開・照合で対応し、多文書の不可分更新が必要と判明した段階で設計する。

外部編集は再索引時に検出し、同じRevisionで内容が変わった場合は競合として明示する。直接編集から新Revisionに取り込む方法は未確定。Gitは任意。公開リポジトリへの研究データの自動pushは行わない。
