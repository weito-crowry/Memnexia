# 11 Phase 1実装計画・受入条件 — Phase 0B-5

状態: REVIEWED DRAFT / 実装計画案。Phase 0Bの最終レビュー済み（12の補正を適用）。実装開始承認ではない。
前提: 07〜10のMVP詳細契約。AGENTS.mdの運用制約を維持する。

## 1. 目的・Scope

Phase 1は独立Pythonライブラリとして、Knowledge Item/Sourceの登録、Markdown保存、Revision、SQLite派生索引、search/readを一連の利用経路として成立させる。FX固有属性は汎用attributesで保持し、金融固有処理は作らない。架空のFX相当fixtureと小さな非金融fixtureで検証する。

対象:
- Python 3.14/uvのパッケージ化、公開Python API、開発依存、lockfile、Git除外。
- 07のItem/Source、文書共通属性、永続ID、Source固定版参照、Item内Relation、Markdownの読み書きと予約節。
- 08の新規/改訂、旧版、checksum、Sourceキー再利用、dirtyマーカー、索引差分更新と再構築、Workspace open時の既知外部変更確認。
- 09の現行Item検索、ID/タイトル/全文/タグ/型付き属性、必須/優先条件、決定論的順位、readの粒度、概算予算と降格、エラー区別。
- READMEの最小利用例、focused testsとWindows実動smoke。

非対象: Articleの実機能、Taxonomy、独立Relationストア、独立Profile実行基盤、意味検索、LLM抽出・統合、CLI/MCP/HTTP/UI、外部編集の自動取込、削除、並行書込、分散ロック、外部DB、FX Adapter・実Agent接続、研究実行、公開パッケージ配布。

05の当初Phase 1には実Finding少数取込も含まれていたが、10で整理した責任境界に従い、実FX Adapterと許可済み実データ取込はPhase 2の最初の作業に移す。Phase 1では架空fixtureで同等の汎用構造を確認する。この分割は研究利用実証を延期して汎用機能を追加するためではなく、別repoの接続を最小Core完成後に直ちに行うため。Phase 1完了はMVP全体完了や研究利用成功を意味しない。

## 2. 構成と依存関係

通常のsrc layoutを採用する。ファイルの物理分割は責務に沿う範囲で軽微に調整可能。将来の空モジュール、抽象クラス、プラグインフレームワークを先行作成しない。

```
Memnexia/
  .gitignore
  .python-version
  pyproject.toml
  uv.lock
  README.md
  AGENTS.md
  src/memnexia/
    __init__.py
    workspace.py
    models.py
    markdown.py
    storage.py
    index.py
    retrieval.py
    budget.py
    errors.py
  tests/
  docs/design/
```

公開入口はmemnexiaパッケージとWorkspaceを中心にする。内部モジュールを利用側の必須import経路にしない。Workspaceは明示パスを取り、研究データや環境変数の暗黙探索をしない。初期化と既存Workspaceのopenを明確に区別し、既存知識を上書きしない。コンテキストマネージャ等の通常のリソース終了手段を提供する。ソースcheckoutと実Knowledge Workspaceは分離し、テストはtmp_pathを使用。サンプルは架空のみ。

Python requires-pythonは初期の対応範囲である >=3.14,<3.15 とし、.python-versionは3.14。uv.lockで開発・実行環境を再現する。ローカル確認済み: Git 2.47.1.windows.1、uv 0.13.7、Python 3.14.10、SQLite 3.53.1、FTS5/trigram基本動作。既存D:/Memnexia/.venvを利用し、不要な再作成はしない。

| 区分 | 採用案 | 理由 |
|---|---|---|
| runtime | Python標準 sqlite3, pathlib, uuid, hashlib, json, datetime等 | 外部DB等を不要とする |
| runtime | PyYAML | YAMLの安全な読込/書込。重複キー検出を実装 |
| runtime | Pydantic v2 | 構造化入力・厳密な型検査、JSON互換モデル |
| runtime | markdown-it-py | Markdown見出し・コードフェンスの解析。独自の不完全な構文解析を避ける |
| build | hatchling | src layoutの通常パッケージ化・editable install |
| dev | pytest, Ruff, mypy | 関連テスト・静的検査 |

第三者依存のPython 3.14/Windows互換性は未検証。Phase 1開始時にuvで解決し、importと実際の利用を確認してlockする。特定版を根拠なく固定しない。依存の重大な互換性問題があればその箇所を報告し、必要最小限の代替を判断する。Tokenizer、Embedding、ORM、CLIフレームワークは追加しない。Pydanticは07の未知属性方針に従い黙ってフィールドを破棄しない。Markdown解析は原文を保持し、書き込み時にレンダリング済みHTMLへ変換しない。

Git除外には.venv、Python/pytest/Ruff/mypyキャッシュ、ビルド成果物と既定のローカルworkspace/等を含める。実Workspaceはrepo外を推奨し、実データの誤登録を防ぐ。lockfileは追跡する。ライセンスはMIT。パッケージメタデータにはMITを設定し、LICENSEを同梱する。公開パッケージ配布は非対象。

## 3. 公開APIの最小形

Workspaceを窓口としてcreate_item、update_item、create_source、update_source、read、search、rebuild_indexを提供する。必要な初期化/openの入口を加える。07〜09の入力/返却意味が正本となる。Pythonの型名は実装時に自然な命名で揃え、契約に反する独自引数や必須Gateを追加しない。create/updateは構造化メタデータとMarkdown本文、readはID/版/粒度、searchはquery/filters/preferred/limit/max_tokens。

Coreの完全readは書き込み用checksumを保持し、Tool向け変換はPhase 2のAdapter。search/readの概算予算契約はPhase 1に含めるがLLM Tool schema登録はしない。モデル呼び出しやネットワークなしで全公開APIが動作する。例外は入力不正、参照なし、競合、文書不正、I/O、索引利用不能等の利用上必要な区別に留める。

## 4. 実装順序

一つの実装ブランチ、既存checkout、単一Codexスレッドで順次実施する。目標は一つの縦断実装であり、下記は依存順であって新規Gateや別PRを要求しない。必要に応じ同じスレッドで限定修正する。

1. パッケージ化・依存確認。小さな架空Item/Sourceを型検査しMarkdownへ保存してreadする最短経路。
2. 旧版保存、更新/no-op、Sourceキー照合、参照確認、checksum競合。正本の内容を維持。
3. SQLite投影、差分更新・dirty・再構築。検索候補を正本へ解決。
4. search/readの条件・ランキング・取得粒度・概算予算を実装し、同一の公開APIで一連の縦断smokeを実行。
5. READMEの最小利用例、関連テスト、Ruff/mypy/diff-check。commit/pushしてChatGPT差分レビューへ進む。

実装branch案: codex/phase1-mvp-core（Phase 0Bがmainへ反映後に作成）。設計PRと実装PRを混在させない。AGENTS.mdを優先し、未commit・未追跡・venvを保護。subagent、parallel、delegation、model escalation、追加worktree禁止。merge/force push/tag/releaseは指示なしに行わない。既存実装・テストがない段階なので新規Coreの関連テスト一式を実行してよいが、繰り返し全件や無関係な他repoテストは要求しない。

## 5. 受入条件（機能単位）

| ID | 実証内容 | 必要な観測 |
|---|---|---|
| P1-1 | 環境・公開API | uv同期、Python 3.14上でimportしWorkspaceを初期化/open |
| P1-2 | 正本の保存/取得 | SourceとItemの登録、Unicode本文/属性・予約節・固定版参照のreadback、UUIDv7/版、非金融fixtureも保存 |
| P1-3 | 改訂/再利用 | 更新と旧版read、no-op、stale checksum/版で上書きなし、Source外部キー再利用/競合、Relation保持 |
| P1-4 | 索引/復旧 | 差分反映、SQLite消失から再構築、旧版保存後中断相当の再実行、索引更新失敗後の正本readと修復、既知同一版外部変更報告 |
| P1-5 | 検索 | ID/タイトル、trigram/短語/混在/特殊文字、タグと型付き属性、必須・優先条件、安定順、正常な空結果と索引エラーの区別 |
| P1-6 | 取得/予算 | reference/overview/full/sections、版指定、Source参照、必須節保持、予算降格/不足の明示 |
| P1-7 | 一貫利用 | Windows実環境の一つの公開API利用例で登録→検索→取得→改訂→旧版確認→索引再構築→再検索が成立 |

IDは確認内容の整理用であり個別Gateや形式的Qualificationを作らない。関連ケースは既存公開APIとtmp_path、必要な故障注入（標準ライブラリ/内部境界のmonkeypatch）で検証し、テスト専用製品APIを追加しない。実動smokeには架空データを使う。pytestでの成功と実モデル利用を混同しない。テスト数やカバレッジ率自体を成果としない。

完了判定: 上記の基本機能が動作し、正本/版/出典の消失や誤った検索成功を生じない。必要な検証結果、未実施、既知制約、commit/PR/CIをChatGPTがレビューする。大規模検索性能、電源断耐久、複数書込、外部編集完全検出、モデル固有トークン精度、実Agent判断品質はPhase 1の必須条件ではない。

## 6. 次Phaseへの引継ぎ

Phase 1後は汎用Coreの完成度向上を目的とする機能追加を先行せず、Phase 2のFX Adapter、少数の許可済み実Finding取込、search/read Tool利用へ進む。既存のDevelopment研究ループへの正規接続は10の段階設計に従う。実Agent/実研究の実行Scope・Budgetはその時点で確認する。Phase 0B-6で07〜11の横断レビューを完了し、ユーザー判断によりMITを採用した。12の補正を適用する。Phase 1実装開始は未承認。
