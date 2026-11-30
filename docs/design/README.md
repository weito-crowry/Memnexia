# Memnexia — 基本設計草案

- 状態: 設計草案 Phase 0B REVIEWED DRAFT / 実用化評価 2026-12-01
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

Phase 1のScopeは11、補正は12を優先する。設計レビュー済み草案。ライセンスは [MIT](../../LICENSE) に決定済み。Phase 1の限定実装は完了済み。以下の実用化評価と設計草案を区別する。

## 実用化評価（2026-12-01）

| 段階 | 判定 | 実績・残課題 |
|---|---|---|
| Phase 1 | 受入済み | Markdown正本、版管理、SQLite索引再構築、予算付きsearch/readの最小Coreを実装しWindowsで検証。 |
| Phase 2 | 受入済み | FX-LLMの限定Adapter、検証済みDevelopment Findingの取込、実モデルのTool CallingによるItem/Source取得を確認。 |
| Phase 3 | PARTIAL | 実研究ループで新規Findingの自動取込と次Agentへの知識継承を確認。後続Agentは既存Ledger contextを使用し、Memnexiaから自発的に検索・取得して判断した事実は未確認。 |
| Phase 4 | 限定評価完了 | 保存済み要求の容量比較では部分圧縮の効果が小さく、参照中心案も現収録範囲で十分な効果を示さなかった。実トークン削減・判断品質の同等性は未測定。 |

関連実装: FX-LLMの [#703](https://github.com/weito-crowry/FX-LLM/pull/703)（Adapter）、[#705](https://github.com/weito-crowry/FX-LLM/pull/705)・[#706](https://github.com/weito-crowry/FX-LLM/pull/706)（実行経路）、[#707](https://github.com/weito-crowry/FX-LLM/pull/707)（自動取込）、[#708](https://github.com/weito-crowry/FX-LLM/pull/708)（receipt再生修正）。[#709](https://github.com/weito-crowry/FX-LLM/pull/709) のコンテキスト圧縮は試作であり、マージしない方針。試作のオフライン比較は送信JSON容量約0.14%減であり、モデル費用の実測ではない。

### 今後の方針

- 既存の最小CoreとFX接続を維持し、実運用で必要となった知識を蓄積する。
- 既存の短期研究contextで十分な場面では、Memnexia検索を強制しない。既存contextにない過去知識、異なる研究系列からの知見、適用条件などが判断に必要となる場面を次の評価対象とする。
- 新機能、網羅的なバックフィル、圧縮、追加の検索基盤は、具体的な利用上の不足と費用対効果が確認できるまで先行実装しない。
- FX-LLMのAuthority、研究正本、評価・開示条件の責任境界を維持する。Memnexia障害が研究正本の保存を妨げない。
- MVP全体の完了とはしない。実研究でのMemnexia固有の判断への寄与、実費用・判断品質の比較、小規模非FX確認は未完了。追加の実モデル・研究は別途承認された範囲で行う。

実研究データ、知識の実体、内部運用情報はこの公開文書に含めない。

## 参考製品

- [OpenViking](https://github.com/volcengine/OpenViking): 段階的詳細度、幅優先の予算配分、カテゴリ別候補取得。特に `openviking/retrieve/context_assembler/{budget,tiers,pipeline,params,gather,render}.py`。
- [Basic Memory](https://github.com/basicmachines-co/basic-memory): Markdown、Entity/Observation/Relation、検索用投影、拡張スキーマ。特に `src/basic_memory/models/knowledge.py`、`schemas/search.py`、`picoschema/inference.py`、`repository/metadata_filters.py`（後三者は `src/basic_memory/` 配下）。
- [Hindsight](https://github.com/vectorize-io/hindsight): Retain/Recall/Reflect、関連候補の限定検索、構造化された統合判断。特に `hindsight-api-slim/hindsight_api/engine/consolidation/{prompts,consolidator}.py`。

過去の会話で確認した実装から設計思想を参照した。製品コードの直接流用は前提としない。実行性能・互換性・検索精度は未検証。
