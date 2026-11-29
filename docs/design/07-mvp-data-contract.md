# 07 MVP中核データ契約 — Phase 0B-1

状態: DRAFT / Phase 0B-1 設計案。Phase 1の実装開始承認ではない。
基準: 01〜06の基本設計。相違がある場合は本書の提案をPhase 0Bレビューで整理する。

## 1. Scope

Phase 1ではKnowledge Item、Source、文書Revision、Item内のRelationと検索索引を実装する。Articleは保存形式と参照意味のみを先に定義し、編集・生成・索引機能の実装は実利用に必要となってから追加する。Taxonomy、独立Relation文書、Graph探索、LLM抽出・統合、専用プラグイン基盤は対象外。

## 2. 文書共通契約

- Markdown UTF-8、先頭にYAML front matter、改行は書き込み時LF。読み込み時はCRLFも許容する。
- 格納先で種別を判定し、ファイル名とidが一致する。タイトルや分類でファイル名を変更しない。
- IDは種別プレフィックス（ki_ / src_ / ar_）と小文字ハイフン付きUUIDv7。Python 3.14標準のuuid.uuid7を使用する。外部IDは別属性。例の短いIDは説明用であり実データとしては不正。
- 必須共通属性: schema_version（整数1）、id（文字列）、revision（正整数、初回1）、title（空でない文字列）、created_at、updated_at（UTC RFC3339文字列）。日時は引用符付きで出力する。CoreがID・Revision・日時を設定する。
- schema_versionは形式の版、revisionは文書の版。更新時もIDとcreated_atを維持する。
- YAMLは安全なデータ読み込みを使用し、重複キーを曖昧に解釈しない。拡張属性はJSON互換の値（有限の数値、文字列、真偽値、null、配列、文字列キーのマッピング）。日時等の暗黙型変換に依存しない。
- 未知のschema_versionは書き換えない。未知のトップレベル属性を黙って捨てない。分野固有属性はattributesに配置する。
- 現行文書と過去版のMarkdownのみ正本。SQLiteのコピー・検索スコア・要約は正本ではない。

## 3. Knowledge Item

共通属性に加え、type（文字列、Domain Profileで定義可能）、status（初期値active。科学的評価状態ではない）、tags（文字列配列）、attributes（マッピング）、source_refs（配列）、relations（配列）を保持する。後4項目は空を許容する。出典未取得の自作仮説等も保存可能だが、出典未確認であることを利用側が区別できるようにする。statusは初期activeのみで足り、ライフサイクル遷移の実装は後続。

本文は次の予約見出しをトップレベルのH2で保持する。コードフェンス内の見出しは区切りとみなさない。同一予約見出しを重複させない。Statementは空でないこと。Scope・Limitationsは記載し、該当なし・不明は明示する（不明を該当なしとみなさない）。Open Questionsは任意。自由記述の追加節も許容し、全体を保持する。初期は概要の別保存・自動生成を行わず、必要な節とメタデータから取得ビューを構成する。

架空例（IDは説明用）:

```markdown
---
schema_version: 1
id: ki_example
revision: 1
title: 市場開始直後の価格変動
created_at: "2026-11-29T00:00:00Z"
updated_at: "2026-11-29T00:00:00Z"
type: market_finding
status: active
tags: [session]
attributes:
  evaluation_domain: development
  interpretation_status: PRELIMINARY
  scientific_assessment: INCONCLUSIVE
  oos_status: NOT_EVALUATED
source_refs:
  - id: src_example
    revision: 1
    relation: context
relations: []
---

## Statement
指定条件では明確な方向性を確認できなかった。

## Scope
対象市場と実験仕様に定められた条件。

## Limitations
- 独立OOSは未評価。
- 正式Evidenceではない。

## Open Questions
異なる市場環境で再現するか。
```

FX固有のtype/attributes/必須評価情報はFX-LLM側のProfile/Adapterの責務。Coreは科学的評価を導出しない。複数出典の異なる評価は出典別に保持し、単一の評価値へ自動集約しない。

## 4. Source

Sourceは外部原情報の識別・版・許可済みスナップショットを管理する。共通属性に加え、external_ref（provider, namespace, kind, id; 各空でない文字列、version/digestは任意文字列）、attributes（任意、JSON互換）を持つ。本文は許可済み引用・説明・取得時の補足を保持し、空でもよい。外部参照のURLやパスは必要時に保持できるが、汎用Coreは外部参照を勝手に解決しない。

外部識別キーは(provider, namespace, kind, id)。namespaceは異なる外部台帳等を区別する利用側の安定識別子。外部のversion/digestとMemnexiaのrevisionは独立する。同一外部キー・同じ内容の再取り込みでは既存Sourceを再利用する。異なる内容やdigestは自動上書きせず、利用側が新Revisionの作成または矛盾として扱う。外部digestは元システムの値を保持し、Markdownのchecksumと混同しない。

Itemのsource_refsは {id, revision, relation}。revisionは必須で根拠の版を固定する。relationは初期context/supports/contradictsを使用可能。判定不能や単なる文脈はcontextとし、Coreが支持・反証を推定しない。複数の独立した根拠は類似本文でも保持する。

## 5. RelationとArticle

Itemのrelationsは {type, target_id, target_revision?} の配列。typeは初期related/supersedesを用意し、Profileで意味を拡張できる。方向は当該Itemから対象Item。対象版指定がなければ現行版への参照。訂正・支持など版の意味が重要な場合は版を固定する。supersedesは新しいItemから旧Itemへの関係であり、旧Itemの削除や科学的無効化を自動実行しない。分類と一般化は別の関係として扱う。

Articleは共通属性、tags、attributes、item_refs（idと任意revision）を持つ。本文は説明と参照に集中する。既定は現行Item参照だが特定版の説明はrevisionを固定する。Article本文に知識本体の複製を必須としない。初期実装でArticle機能は作らない。

## 6. Revisionと保存構造

```
workspace/
  items/<id>.md
  sources/<id>.md
  articles/<id>.md
  history/items/<id>/<revision>.md
  history/sources/<id>/<revision>.md
  history/articles/<id>/<revision>.md
  profiles/
  schemas/
  .index/knowledge.sqlite3
```

過去版だけをhistoryに保存し、最新revisionは現行ファイルで参照する。historyの版番号は6桁ゼロ埋め（6桁を超える場合は切り捨てない）。版指定readは現行とhistoryを解決する。過去版は検索の通常候補から除外する。

単一書き込み主体で、更新時にexpected_revisionと現行ファイルのSHA-256 checksumを照合し、旧版を保存後、同一ディレクトリの一時ファイルから現行ファイルを置換する。索引は正本保存後に更新する。旧版と現行ファイルの同一Revisionが一時的に共存しても、内容が同じなら再実行可能とする。異なる場合は無断上書きしない。詳細な書き込みAPI・再試行・索引復旧・外部編集取扱いはPhase 0B-2で具体化する。多文書トランザクションは先行実装しない。

## 7. FX-LLM接続の設計入力

現行のDevelopmentFindingRecordとResultReferenceRecordの構造および実データ詳細取得を確認済み。一覧投影ではlimitations等が省略されるため詳細取得を用いる。Finding自体と関連ResultRefを独立したSourceとして参照し、初期は1 Finding -> 1 Item。意味的な統合や重複研究の判断を行わない。

- finding_id/content_digest -> Finding Sourceのexternal_ref.id/digest
- title/statement/limitations/suggested_followup -> Itemのtitle/Statement/Limitations/Open Questions
- interpretation_status/classification_snapshot -> FX拡張属性
- source_result_refs -> Result Sourceと版固定参照。hypothesis/specificationの版、result_digest、assessment情報を出典別に保持
- supersedes_finding_id -> 解決できる場合にsupersedes Relation
- 適用条件は対応する仮説・仕様等の許可済み情報から取得し、欠落時は不明を明示。推測で補わない

再取り込みはAdapterがFinding Sourceの外部識別キーとItemの明示的な取り込み元キー（FX Profile属性）を照合して既存Itemを再利用する。キーの具体的な形式・取り込み失敗からの再開は0B-4で確定する。Coreに金融固有の重複判定を実装しない。実データは公開リポジトリに載せない。取り込み時の開示可否はFX Adapterが制御する。

## 8. Phase 0B-1の残事項

本書の型・ID・本文節・Sourceキー・Article延期は設計判断案。次工程で保存/更新/索引復旧契約、search/readの返却契約、FX Adapterの条件マッピング、実装受入、ライセンスを整理する。実行済みの環境確認はPython 3.14、SQLite FTS5、架空日本語trigramの基本動作まで。依存ライブラリ互換性と検索品質は未評価。製品コードや研究実行は未着手。
