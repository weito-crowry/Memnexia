# 02 アーキテクチャと責任境界

## 構成

```mermaid
flowchart TD
  A[FX-LLM Research Agent] --> T[Tool Adapter]
  F[FX-LLM Research Authority / Ledger] --> X[FX Knowledge Adapter]
  X --> K[Knowledge Core API]
  T --> K
  P[Knowledge Processor: optional] --> K
  K --> M[Markdown canonical store]
  M --> I[SQLite derived index]
  I --> R[Retrieval and Ranking]
  R --> C[Context Assembler]
  C --> T
  D[Domain and Task Profiles] --> K
  D --> C
  X --> D
```

Memnexia本体はFX-LLMに依存しない。FX AdapterはFX-LLM側が所有し、研究正本の参照・変換・開示範囲を管理する。Domain Profileは知識型、属性、出典形式、抽出・統合の規則を定める。Task Profileは検索優先順位、候補配分、詳細度、必須返却項目を定める。

| 責任 | 所有者 |
|---|---|
| 仮説、実験、統計評価、科学的判定 | FX-LLM |
| Development Finding / 正式Evidence・Finding・Conclusion | FX-LLM |
| Budget、Authority、OOS、Exposure、情報開示可否 | FX-LLM |
| FX研究データの変換・出典解決・開示制御 | FX Adapter |
| Memnexiaの知識文書・独立ID・改訂・参照・分類 | Knowledge Core |
| 検索・ランキング・コンテキスト構成 | Knowledge Core |
| 意味的な抽出、統合提案、記事編集 | 外部AgentまたはKnowledge Processor |
| 統合の科学的妥当性、正式評価への反映 | FX-LLM |

Memnexia上の統合知識はFX-LLMの正式Knowledgeを置換しない。Development由来の記述を統合しても正式Evidenceに昇格しない。Sourceの評価値はFX-LLMから与えられるスナップショットであり、Memnexiaが独自に書き換えない。

## 開示境界

FX Adapterは、対象Workspaceで利用が許可された原情報・派生情報のみを取り込む。検索段階で非公開データを除外するだけではMarkdownそのものから漏れるため不十分。Protected OOSや異なる権限範囲の情報を無断で複製しない。出典解決はFX-LLMの正規API・権限制御を経由する。失効・開示範囲変更の扱いは接続設計で決定する。MVPでは開示許可済みDevelopmentの単一Workspaceに限定する案とする。

## 接続と実装

独立Pythonパッケージを推奨。FX-LLMはPython APIを直接呼び出し、既存ModelAccessのToolに変換する。CLIは確認・索引再構築に利用。MCP/HTTP/UIは必要性確認後の追加。Processorは任意で、既存Agentのモデル実行を再利用する。分散キュー、独自モデル実行基盤、汎用プラグインランタイムは初期不要。
