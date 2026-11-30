# Memnexia 開発指示

## 目的と現在段階

MemnexiaはLLM向けの汎用外部記憶・知識アクセスエンジンである。現在はPhase 1のCore実装、Phase 2のFX-LLM接続と実モデル取得、Phase 3の自動知識蓄積まで実証済み。実研究AgentのMemnexia経由の自発的な知識継承は未実証であり、Phase 4の評価では既存コンテキスト圧縮の費用対効果が不足したため追加実装を保留する。最新状況は [docs/design/README.md](docs/design/README.md) の実用化評価を参照する。設計文書は [docs/design/README.md](docs/design/README.md) を起点とする。DRAFTの記述を凍結済み実装契約とみなさず、対象Scopeと受入条件が明示された作業のみ実施する。Phase 1の実装範囲は [11-phase1-implementation-plan.md](docs/design/11-phase1-implementation-plan.md)、契約補正は [12-phase0b-review.md](docs/design/12-phase0b-review.md) を優先する。

最初の実用化目標は、少量の既存知識を保存・検索し、実Agentが能動取得して判断に利用し、新しい知識を蓄積して次のAgentへ引き継げること。全機能の完成、形式的Gateや大規模な周辺基盤の整備を成果としない。

## コミュニケーション・作業判断

- 日本語で結果を先に報告する。確認済み事実、推測、未確認事項を分け、変化し得る状態は必要な箇所を現物・Git・実行結果で確認する。
- 作業開始前に目的、対象範囲、維持すべき契約、受入条件を把握する。不足情報は関連文書・コードから解決し、通常の設計判断で承認往復を増やさない。
- 最小の変更で目的を達成する。繰り返し発生する不具合には関連する回帰テストを追加するが、同種の問題が続く場合は作業目的と費用対効果を再評価する。
- 実装・commit・push・PR作成だけを完了とみなさない。必要な検証、レビュー、未解決事項、merge状態を区別する。文書だけの変更にコードテストを機械的に要求しない。

## 設計原則

- 知識の正本はMarkdown（構造化メタデータを含む）。SQLiteは正本から再構築できる検索用の派生索引。二重正本にしない。不一致時は対象ID・Revision・出典・責任主体を確認し、索引や新しいタイムスタンプを根拠に正本を上書きしない。正本保存の成功と索引更新の成否は分離する。
- Knowledge Item、Article、Source、Relationを区別する。出典・適用条件・Revision・評価状態を失わない。索引や要約によって意味を変更しない。
- 検索とコンテキスト構成は原則生成LLMなしで動作する。抽出・統合等に必要なモデル利用は外部Agentまたは交換可能な処理に委ねる。
- 汎用CoreはFX-LLMに依存しない。金融固有のSchema、Profile、Adapter、科学的判断はFX-LLM側に残す。FX-LLMの実験結果、Evidence、Authority、OOS・Exposureの正本を置換しない。
- 研究結果、実Knowledge Workspace、認証情報、非公開データは公開リポジトリに含めない。サンプルは架空または公開許可済みデータに限定する。
- Python 3.14、uv、Windowsネイティブを初期の開発環境とする。依存ライブラリの互換性は採用前に実測確認する。Docker/WSL、外部DB、常駐サービスを初期の必須条件にしない。
- 単一書き込み主体・必要最小限の文書更新契約から開始し、実害が確認されていない分散処理や高度な排他を先行実装しない。

## 役割とScope

ChatGPTは調査、要求・設計、Scope決定、GitHub差分レビュー、完了判定を担当する。Codexは指定Scope内の実装、関連テスト、必要な実動確認、commit/pushを担当する。

Codexは単一エージェントで順次作業する。サブエージェント、multi-agent、delegation、parallel agent work、model escalation、他エージェントによるレビューを禁止する。重複調査、過剰探索、無関係なリファクタリング、勝手なPhase拡大を行わない。想定外の問題は範囲を広げず報告する。

設計上の未決事項を実装者の独断で固定しない。テストのためだけの製品APIや新たなGateを追加しない。作業後に何が実証できるかを明確にする。

## 実装方針

- 責務と公開APIの境界に沿ってモジュールを構成する。サイズ制限への対処は責務分割を優先し、単なる行数削減、意味のない薄いラッパー、巨大テストの機械的分割を目的としない。
- 変更前の挙動と互換性を必要な範囲で維持する。新規依存、抽象化、バックグラウンド処理、追加Gateは必要性と費用を比較して導入する。
- 正本の消失・意図しない上書き・出典喪失・開示範囲逸脱・結果不明時の重複更新を防ぐ。その他の仮想的な障害対策を理由に初期実装を肥大化させない。
- 実行結果不明、通信切断、タイムアウトを未実行と断定しない。既存ID、Revision、保存結果、必要なら実行状態を照合してから再試行する。
- 運用Workspaceとテスト用データを分離する。テストにはtmp_pathと架空fixtureを優先し、実データ・認証情報・環境固有パスをコミットしない。

## Git運用

- 作業開始時にbranch、HEAD、working treeを確認する。必要時にorigin/mainとPRを確認する。
- 既存checkoutを優先する。新しいworktreeは明示指示がない限り作らない。共有branchからの実装は通常の作業branchで行い、既存PRの修正は同じbranchを使用する。
- 未commit差分、未追跡ファイル、ローカル設定、Knowledge Workspaceを保護する。破壊的reset、checkout、stash、削除、上書きをしない。安全に統合できない競合は報告する。
- Gitを追跡対象コードの正本とする。同一branch名だけで同期済みと判断せず、必要な場合はHEADとworking treeを確認する。
- 指定された実装・検証後、関連ファイルだけを明示的にstageしてcommit/pushし、ChatGPTのレビューを受ける。read-only調査は不要なcommitをしない。
- merge、force push、公開履歴を書き換えるrebase、tag、release、本番反映は明示依頼がない限り行わない。

## 開発ツール・コードサイズ

開発コマンドの詳細は [docs/development.md](docs/development.md) を参照する。既存のuv環境を使用し、ローカルの.venvやuv.lockを不要に再作成しない。WindowsネイティブPython 3.14を使用する。新しいコードのRuffルール・mypy strictを理由なく緩めない。

Python変更時の基本確認:

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest <関連テスト>
git diff --check
```

対象Pythonファイルをstageした後にサイズ検査を実行する。作業ツリーではなくGit stage-0 blobが計測対象であり、未stage変更は含まれない。

```powershell
uv run python scripts/check_python_module_size.py --check
uv run python scripts/check_test_module_size.py --check
```

- `src/**` と `scripts/**` のPythonファイルは65,536 bytes以下かつ1,500物理行以下。いずれかを超える場合は責務を整理して上限内に収める。自動生成物等の例外は必要性を明示してレビューする。現時点で製品コードの例外はない。
- `tests/**/test_*.py` は50,000 bytes以上で責務レビュー、100,000 bytes以上で詳細レビューが必要。未承認の場合は検査に失敗する。サイズだけを理由にテストを分割しない。
- 大型テストの例外を追加する場合は理由と承認時のサイズをレビューで明示する。承認済みサイズを超える増加は再レビューし、縮小時は例外を縮小・不要なら削除する。単に検査を通すため承認を追加しない。初期チェッカーの自動判定はレビュー段階のみであり、承認サイズの厳密なratchetは実際に例外が必要になるまで追加しない。
- CIや自動Git Hookは現時点では未導入。必要になった場合に用途と実行環境を決める。手動検査をCI成功と表現しない。

## 検証・報告

変更に応じたfocused pytest、Ruff、mypy、diff-check、必要な実動smokeを選択する。Full pytestや全Gateを機械的に要求しない。モックの成功と実Agent利用を区別する。研究・モデル利用は承認済みScope/Budget内に限定する。関連テストを優先し、必要なE2Eを単体テストの成功で代替しない。テストを実行した場合は最終終了コード・要約を確認してから判定する。途中経過、収集件数、未実施、環境制約をPASSとしない。

報告には変更範囲、維持した挙動、テストと未実施項目、実害のある未解決事項、commit SHA、push先・PR、次の最小作業を含める。実装済み・検証済み・レビュー済み・merge済みを区別する。既知の制約や指示外の判断も記載する。CodexBridgeでタスクを開始・継続した場合はThread ID、取得可能ならTurn IDを報告する。既存タスクの結果不明時は状態を照合し、重複送信しない。

## 参考製品・ライセンス

OpenViking、Basic Memory、Hindsightの設計思想を参照する。ライセンス条件を確認せず製品コードをコピーしない。本リポジトリは [MIT License](LICENSE) を採用する。利用側の研究データ・Workspaceの内容には自動適用しない。
