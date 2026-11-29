# Memnexia 開発指示

## 目的と現在段階

MemnexiaはLLM向けの汎用外部記憶・知識アクセスエンジンである。現在はPhase 0B詳細設計・レビュー完了、Phase 1実装開始前。設計文書は [docs/design/README.md](docs/design/README.md) を起点とする。DRAFTの記述を凍結済み実装契約とみなさず、対象Scopeと受入条件が明示された作業のみ実施する。

最初の実用化目標は、少量の既存知識を保存・検索し、実Agentが能動取得して判断に利用し、新しい知識を蓄積して次のAgentへ引き継げること。全機能の完成、形式的Gateや大規模な周辺基盤の整備を成果としない。

## 設計原則

- 知識の正本はMarkdown（構造化メタデータを含む）。SQLiteは正本から再構築できる検索用の派生索引。二重正本にしない。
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

## Git運用

- 作業開始時にbranch、HEAD、working treeを確認する。必要時にorigin/mainとPRを確認する。
- 既存checkoutを優先する。新しいworktreeは明示指示がない限り作らない。共有branchからの実装は通常の作業branchで行い、既存PRの修正は同じbranchを使用する。
- 未commit差分、未追跡ファイル、ローカル設定、Knowledge Workspaceを保護する。破壊的reset、checkout、stash、削除、上書きをしない。安全に統合できない競合は報告する。
- 指定された実装・検証後にcommit/pushし、ChatGPTのレビューを受ける。read-only調査は不要なcommitをしない。
- merge、force push、公開履歴を書き換えるrebase、tag、release、本番反映は明示依頼がない限り行わない。

## 検証・報告

変更に応じたfocused pytest、Ruff、mypy、diff-check、必要な実動smokeを選択する。Full pytestや全Gateを機械的に要求しない。モックの成功と実Agent利用を区別する。研究・モデル利用は承認済みScope/Budget内に限定する。

報告には変更範囲、維持した挙動、テストと未実施項目、実害のある未解決事項、commit SHA、push先・PR、次の最小作業を含める。実装済み・検証済み・レビュー済み・merge済みを区別する。

## 参考製品・ライセンス

OpenViking、Basic Memory、Hindsightの設計思想を参照する。ライセンス条件を確認せず製品コードをコピーしない。本リポジトリは [MIT License](LICENSE) を採用する。利用側の研究データ・Workspaceの内容には自動適用しない。
