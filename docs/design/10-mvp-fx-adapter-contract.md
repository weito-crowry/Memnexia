# 10 MVP FX Adapter・データ変換契約 — Phase 0B-4

状態: DRAFT / 設計案。FX-LLM側実装・モデル実行・研究実行の承認ではない。
前提: 07〜09。FX Adapter、FX Profile、研究判断、Authority、開示はFX-LLMが所有。Memnexiaは汎用Python Core。
確認基準: FX-LLM main e9f020a2ff40b6ab61184e520a9a4062ab024cbe。実Research LedgerのFinding詳細、対応するHypothesis/Specification指定版、Development Result詳細の読み取りに成功。実データは本書に掲載しない。

## 1. 現行契約と制約

参照箇所（FX-LLM）:
- src/fx_cli/exploration/research_ledger/contracts.py
- scripts/research_ledger_findings.py (project_development_finding, resolve_finding_sources)
- scripts/research_ledger_execution_read.py (read_development_result)
- scripts/local_research_cycle_ledger_execution.py (_register_summary_finding)
- scripts/local_research_cycle_ledger_context.py (build_context_payload, validate_selection)
- docs/design/research_layer_vnext/26-research-ledger-phase6a-design.md
- docs/design/upper_research_responses_agent.md、src/fx_cli/exploration/upper_research/agent_tool_contracts.py

Development Findingの一覧投影はlimitations、suggested_followup、authorを省略する。取り込みには詳細投影を用いる。FindingのtitleはID主体の自動生成の場合があり、検索用の題名・条件を仮説と仕様から補う必要がある。source_result_refsは複数可、各参照にresult/assessment digest、仮説・仕様ID/版、評価が含まれる。content_verification/source_verificationは投影時の検証結果であり、scientific assessmentとは別。実取得でVERIFIEDとINCONCLUSIVEの共存を確認した。仮説の反証条件があっても実評価がNO_PREDECLARED_RULEなら再判定しない。

## 2. 配置・読み取り

AdapterはFX-LLMリポジトリ側のPythonモジュールとして配置する。最初の変換処理は関数群で足り、独自サービスやMCPサーバーを設けない。Memnexiaは通常のPython依存として呼ぶ。開発時のローカルパッケージ接続はPhase 1/2の実装指示で決定。

入力は明示されたResearchLedgerServiceとWorkspace、およびFX側で利用が許可されたFinding ID集合。既存のquery_development_findings/get_development_findingと詳細投影、get_hypothesis/get_specificationの指定版、既存read_development_resultによる検証済み投影を利用する。MCPは今回の調査に使ったが実装時の必須経路ではない。取得時に正規の開示境界を守り、台帳DBや実験Artifactを直接コピー・探索しない。

初回実証は許可済みDevelopmentの少数Findingに限定する。現在の検証状態がVERIFIEDのFinding/Resultを通常の研究参照用として取り込む。未確認/不一致は取り込み対象外として理由を記録し、他の正常Findingを妨げない。これは初回Scopeであり、汎用Coreで未検証知識や反証を拒否する規則ではない。科学的INCONCLUSIVE等は取り込み可能。実データの公開リポジトリへの登録は禁止。利用側の開示許可がない場合は架空fixtureだけを使う。

## 3. 変換契約

初期は1 Finding -> 1 Knowledge Item。LLMによる抽出・数値再生成・意味的統合は不要。入力の各ResultRefのexact identityを解決し、Findingのsource snapshotとの対応を確認する。仮説/仕様は参照版を取得し、現行版にすり替えない。Hypothesisのメタデータは版付き本文と異なり現行メタデータである可能性があるため、分類はFindingのclassification_snapshotを優先する。

| Item項目 | 変換元 |
|---|---|
| type | fx.development_finding |
| title | 対応する仮説/仕様の題名（複数なら安定順で重複除去、元Finding titleも保持） |
| Statement | 元Finding statement。観測内容・数値を変更しない |
| Scope | 各参照版の仮説scope、仕様の条件・データ要件のうち許可済み内容。結果の適用範囲と仮説の意図を区別 |
| Limitations | 元Finding limitations、Development-only/正式Evidenceでない旨、確認できない条件 |
| Open Questions | suggested_followup |
| Hypothesis Context（追加節） | 研究質問、仮説claim、prediction、falsification_condition。観測結果とは明確に分離 |
| tags | classification_snapshotから得る研究family/domain/purpose等と許可済み分類 |
| attributes | evaluation_domain=development, finding_type, interpretation_status, origin key, classification_snapshot, 元Finding title, 参照別評価、OOS/経済性情報、検索用の条件属性 |
| source_refs | Finding Sourceと各Result Sourceの固定Revision。relation=contextが既定 |
| relations | supersedes_finding_idが解決できる場合のみsupersedes。未解決時は外部参照IDを保持して後から関連付け |

条件や属性を得るために任意の自由文をLLMに解析させない。instrument/timeframe等は正規の構造化入力や実行仕様から明確に取得できる場合のみ検索用スカラーに設定。legacyの自由文のみならScopeに原文を保持し、スカラー未取得を許容。複数Resultで値が異なる場合も単一の値へ決め打ちしない。初期の属性filterは欠落をnullと区別するので、不明な属性を必須条件として使わない。具体的なDSL/データ要件の型ごとの変換はFX側の実装で限定対応し、未対応形式を推測で補わない。

assessment_status/reason/economic_decision、OOS・統計状態等は出典ごとに保持する。Itemの検索用scientific_assessmentは全出典で値が一致する場合のみ設定できる。不一致なら単一値を作らず出典別評価を必須返却情報にする。経済評価未実施、未評価、判定不能、反証を区別。正式Evidence/Knowledgeを作成したと表現しない。

## 4. Sourceと出典解決

provider=fxllm、namespaceはFX側の安定した台帳識別子（パスや実行時刻ではない、利用側が指定する）。kind=development_findingまたはdevelopment_result、id=元のfinding_id/result_ref_id。digestは元のcontent_digest/result_digest。外部版がない不変レコードに架空のversionを付けない。

Finding Sourceには元タイトル、author、created_at、content/source verificationの取り込み時点の状態、元Finding ID/digest、参照結果ID/digest、許可済み原記述を保持。Result Sourceにはresult_ref_id/digest、execution_id、hypothesis/specificationのID/版、specification_content_digest、assessment_digest、評価と許可済み集計指標・条件を保持。仮説/仕様の正確な版参照も保持し、独立Sourceとして管理する必要が出るまではResult Sourceの出典属性で扱う。実験生データ、認証、内部ファイルパス、legacyの非公開シートURL・移行Artifact参照、Protected OOSは無条件に複製しない。自由文についても開示範囲をFX側で判断する。

verificationは取り込み時点のスナップショット。将来にわたる最新状態保証ではない。正本の再確認が必要な研究判断はFX側の正規APIで解決する。実証は単一開示範囲のWorkspaceとし、動的な権限失効・複数権限間共有は対象外。開示範囲変更時は利用側が該当Workspaceの利用を停止/再構築できる運用とする。Memnexia検索filterで権限を実現しない。

## 5. 再取り込み・中断再開

Itemのattributesにorigin_provider, origin_namespace, origin_kind, origin_id, origin_digestを保持する。最初の4値が取り込み元キー。FX AdapterがCoreの属性一致search（空query、filters）で現行Itemを照合する。検索索引障害は08の再構築で対応。完全一致件数を確認し、複数Itemが存在する場合は対象を推測しない。Sourceの外部キー照合は08のcreate_sourceを利用。

先に対象FindingとResultの入力を取得・確認し、Sourceを順次登録し、最後にItemを登録する。初回登録時に必要なIDはCoreで生成。再実行時は外部キー・origin keyで既存文書を探し、同一外部digest・同じ変換内容なら再利用。単なる再取得時刻を内容同一性に混ぜない。Sourceが保存済みでItem未作成ならSourceを再利用してItemを作成する。Item保存結果が不明なら次回はorigin keyを照合して再開する。単一書き込み主体を前提とする。

元の不変IDでdigestが変わる場合は原情報不一致として報告し、既存知識を自動上書きしない。異なるFinding IDは別Item。変換方針変更や後継参照の追加は既存内容を読み、明示的にupdateする。既存Itemが人/知識整理処理によって編集されている場合は再取り込みで上書きしない。汎用操作ID台帳や多文書トランザクションを新設しない。

取り込み結果は元ID、Item ID/revision、Source参照、created/reused/updated（明示更新時）/skipped/error、理由を返す。部分完了を成功全件とみなさない。既存研究結果・Findingの保存を先に完了させ、Adapter失敗はFX研究正本の保存を妨げない。初期は明示的な取り込みコマンド/既存runnerからの呼び出しでよく、常駐キューやイベントバスは不要。

## 6. 実Agent接続の段階

既存のPhase 6-A Development研究ループには、immutable context snapshotに候補とconsidered_result_refs/considered_finding_refsを限定する選択契約がある。現在のResponses Agentには正規の8 Toolとidentity digestがあり、単純に2 Toolを追加すると既存契約に影響する。これを無断で変更しない。

Phase 2ではFX側の再利用可能なread-only Tool Adapter（memnexia_search, memnexia_read）を実装し、既存ModelAccess/ModelRuntimeCoreを通じた限定的な研究判断Agentで実モデルの能動取得を確認する案とする。既存研究候補・許可済み知識の小規模な判断課題を使用。実際の研究判断（どの仮説を優先するか、何が未確認か、重複研究を回避する理由等）を返し、引用したItem ID/Revision・元Finding/ResultRefを記録する。これは独立した実モデル利用評価であり、既存本番ResearchAgentの接続完了や正規Submissionを意味しない。既存のモデル呼び出し・予算・ジャーナルを再利用し、テスト専用のMemnexia製品APIを設けない。実モデル実行には別途Scope/Budgetの承認を要する。

Phase 3では、既存研究Agent/runnerへの明示的なDevelopment用接続を設計する。正規Toolのschema/identity、ContextManifest、considered refsの検証を維持する。動的に取得した出典を選択根拠に使う場合は、対象iterationに紐づく実際の許可済みTool返却からFX側が参照可能集合を構成し、従来の固定snapshotと区別するか、固定snapshot内の許可済み参照のみに初期Tool対象を限定する。後者を最初の接続候補とし、必要なら前者をFX側の限定設計で追加する。Tool返却にない参照の捏造を許容するために既存選択検証を外さない。新しい研究結果は既存FX正本へ保存後、Adapterで取り込み、次Agentの利用を確認する。実装前に現行経路を再確認して最小の接続範囲を確定する。

Phase 2/3の評価では取得ログだけで利用成功とはしない。研究判断に参照知識が具体的に反映され、適用条件・評価状態が正しく扱われたかを出力と突き合わせる。既存方式との比較は同一の許可済み知識・課題・モデル/予算条件を用いる。優位性は実測前に主張しない。

## 7. 受入と残事項

Phase 1 CoreはFX固有データを依存に持たず、架空fixtureで上記の構造を保存・検索・再取得できればよい。Phase 2以降はFX側実Adapterで少数の許可済み実Findingの変換・再取り込み・中断再開・評価属性/参照版保持を確認する。FX Adapterの実装、開示許可済み対象・Workspaceパス、実モデル予算、既存ResearchAgentへの正確な接続差分は未確定。今回の実データ確認はread-onlyで、取り込み・研究実行・モデル実行は未実施。
