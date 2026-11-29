# Memnexia — 基本設計草案

- 状態: Phase 0B REVIEWED DRAFT / 2026-11-29
- 名称: Memnexia（確定）。汎用Knowledge Engineとして設計する。
- 目的: LLMがTool経由で外部知識を能動的に探索し、必要な粒度・予算で取得する。研究結果によって知識が成長する。
- 合意済みの方向性: 汎用エンジン、能動検索、Markdown正本と検索補助DB。FX-LLMは最初の利用者。
- その他の契約は設計提案であり、実装開始の承認や凍結設計ではない。

## 文書構成

1. [要求仕様](01-requirements.md)
2. [アーキテクチャ・責任境界](02-architecture.md)
3. [データモデル・保存仕様](03-data-model.md)
4. [API・検索・コンテキスト契約](04-api-contract.md)
5. [知識成長・評価・開発計画](05-development-plan.md)
6. [全体レビュー・未決事項](06-design-review.md)

## MVP詳細契約（Phase 0B）

7. [中核データ契約](07-mvp-data-contract.md)
8. [保存・改訂・索引契約](08-mvp-storage-contract.md)
9. [検索・取得契約](09-mvp-retrieval-contract.md)
10. [FX Adapter・データ変換](10-mvp-fx-adapter-contract.md)
11. [Phase 1実装計画・受入条件](11-phase1-implementation-plan.md)
12. [Phase 0B横断レビュー・実装前整理](12-phase0b-review.md)

Phase 1のScopeは11、補正は12を優先する。設計レビュー済み草案。ライセンスは [MIT](../../LICENSE) に決定済み。Phase 1実装開始は未承認。

## 参考製品

- [OpenViking](https://github.com/volcengine/OpenViking): 段階的詳細度、幅優先の予算配分、カテゴリ別候補取得。特に `openviking/retrieve/context_assembler/{budget,tiers,pipeline,params,gather,render}.py`。
- [Basic Memory](https://github.com/basicmachines-co/basic-memory): Markdown、Entity/Observation/Relation、検索用投影、拡張スキーマ。特に `src/basic_memory/models/knowledge.py`、`schemas/search.py`、`picoschema/inference.py`、`repository/metadata_filters.py`（後三者は `src/basic_memory/` 配下）。
- [Hindsight](https://github.com/vectorize-io/hindsight): Retain/Recall/Reflect、関連候補の限定検索、構造化された統合判断。特に `hindsight-api-slim/hindsight_api/engine/consolidation/{prompts,consolidator}.py`。

過去の会話で確認した実装から設計思想を参照した。製品コードの直接流用は前提としない。実行性能・互換性・検索精度は未検証。
