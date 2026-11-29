# 04 API・検索・コンテキスト契約

## API境界

Programmatic APIは保存、更新、出典登録、検索、取得、索引再構築を提供する。LLM向けToolは利用側が必要な機能のみ公開する。初期は読み取り系に限定し、書き込みはFX Adapterまたは許可された知識整理処理を通す。

| Tool | 要求 | 返却 |
|---|---|---|
| describe | namespace/profile | 知識型、属性、利用可能なTask/ビュー |
| search | query, filters, preferred, limit, max_tokens | ID・版・短い概要・条件・評価・検索順位 |
| read | ids/refs, detail, sections, max_tokens | 指定知識と出典参照。要求版を識別 |
| context | query, task, filters, preferred, max_tokens | 用途別に構成したKnowledge Package |

browse、related、sources、write、linkは将来の独立Tool候補。MVPではreadで出典参照や関連IDを取得可能とする。API名・引数は草案。

```json
{
  "query": "平均回帰の既存研究と未解明事項",
  "task": "hypothesis_generation",
  "preferred": {"instrument": "USDJPY", "timeframe": "M5"},
  "max_tokens": 3000
}
```

```json
{
  "status": "ok",
  "items": [
    {"id": "K-example", "revision": 1, "type": "market_finding",
     "title": "低ボラティリティ時の平均回帰", "detail": "overview",
     "content": "指定条件で検証したが判定不能。",
     "attributes": {"instrument": "USDJPY", "timeframe": "M5", "assessment": "INCONCLUSIVE"},
     "source_refs": [{"id": "S-example", "revision": 1}],
     "limitations": ["独立OOS未評価"]}
  ],
  "retrieval": {"has_more": false, "index_state": "current"},
  "budget": {"max_tokens": 3000, "estimated_tokens": 200, "count_method": "estimate"}
}
```

例は架空。数値やステータスを実測値としない。JSON/Markdown等の出力形式は選択可能な設計とし、同じ情報を二重にLLMへ供給しない。返却不能・未取得・不明・予算不足を区別する。

## 検索

MVPはID/タイトル、全文、タグ、属性。必須条件（アクセス制約含む）は候補取得前に適用し、優先条件は順位調整に使う。検索範囲の広い知識を取得しても適用範囲が一致するとは扱わない。初期は決定論的な順位と安定IDによる同点処理。将来の候補: ベクトル検索、RRF、型付き関係探索、MMR、再順位付け。統合候補の照合は通常の利用検索とは目的が異なる。

## コンテキスト構成

- 必須属性を持つ短いビューを優先し、幅広く候補を確保してから有用な候補を詳細化する。
- 概要、全文、部分取得を区別する。予算不足なら低い詳細度に戻し、それでも不足する場合は参照のみまたは除外する。
- FX Profileでは評価区分、適用条件、評価状態、OOS・経済性の未評価等、誤解防止に必要な項目を定義する。主張だけを切り出して意味を変えない。
- 独立した根拠を本文類似で消さない。出典詳細に個別予算を設定できる設計は将来候補。
- 返却メタデータ・整形込みの予算を計測する。概算の場合は明示し、厳密な上限保証とは区別する。FX側が全体のModelAccess予算を管理する。
- 検索関連度、有用性、科学的評価状態を独立に扱う。過去に供給したことだけを理由に自動除外しない。

技術候補: Python 3.14 / uv / SQLite FTS5 / Pydantic / YAML / JSON Schema。日本語はtrigram等の部分文字列検索と短語処理を小規模比較。ライブラリ・FTS5の実環境互換性は未検証。
