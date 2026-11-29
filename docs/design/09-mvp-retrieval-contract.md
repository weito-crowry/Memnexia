# 09 MVP検索・取得契約 — Phase 0B-3

状態: DRAFT / Phase 0B-3 設計案。実装開始承認ではない。
前提: 07、08。通常検索は現行Knowledge Item、readは現行/旧版Item・Source。生成LLMなし。FX固有の属性・科学的評価・Tool登録はFX-LLM側。

## 1. Python APIとTool境界

Workspaceを開いたCoreインスタンスにsearch(query="", *, filters=None, preferred=None, limit=10, max_tokens=None)とread(id, *, revision=None, detail="full", sections=None, max_tokens=None)を設ける。具体的なPython型名は実装時に揃える。readの完全取得は保存/改訂のためのchecksum、文書メタデータと本文を返す。Tool AdapterはJSON互換の返却に変換し、LLM向けにchecksum等の更新専用情報を重複供給しない。

LLM向けの最初のToolはsearch/readのみ。Tool側はmax_tokens既定2000、limit既定10とし、利用側の予算で設定できる。Python APIのmax_tokens=Noneは無制限であり、LLM用Toolでは省略時に既定を適用する。正の整数を受ける（boolを整数として扱わない）。limitは初期最大100。単一IDのreadから始め、一括read、ページングカーソル、describe/context/browse/related/sourcesの独立Toolは必要時に追加する。Python APIのSourceキー照合は08の登録経路で利用し、LLMへ書き込みや外部Source解決を公開しない。

## 2. search入力・候補選定

queryは文字列。空または空白のみなら属性・タグ等による絞り込み、条件もなければ現行Itemの安定ID順一覧とする。ID完全一致を認識する。その他はUnicode NFKC+casefoldで検索用文字列に正規化し、空白区切りの語を重複除去。本文・タイトル・属性の正本は変更しない。タグ・属性の条件一致には全文検索用正規化を適用しない。

全文候補は検索語のいずれかがタイトルまたは本文に含まれるItem（OR）。検索語を含まない候補を黙って追加しない。自然言語文の意味検索・形態素解析・同義語展開は行わない。Tool説明には「短いキーワードを空白区切りで指定する。該当なしなら語や条件を変更する」と記載する。

filtersとpreferredは同じ平坦な条件マッピング。対応キーはid、type、status、tags、attributes.<直接のキー>。id/type/statusは文字列、tagsは非空の文字列配列（すべて含む）、attributesの値はJSONスカラー（文字列・数値・真偽・null）。欠落はnullと区別し、真偽を数値と同一視しない。大小文字は区別する。ネストした属性の参照、OR/NOT/範囲演算、任意SQLは後続。未知の条件キーや型不正は無視せず入力不正を返す。分野固有属性の未知のキーは欠落として評価する。

filtersはANDで必須一致。preferredは一致数を順位付けに使い、不一致だけで除外しない。条件のみの検索も可能。FXの科学的評価状態を検索関連性や信頼度スコアへ自動変換しない。アクセス範囲は取り込み前のWorkspace境界で制御し、filtersを権限制御の代替にしない。

## 3. FTS5・日本語検索

SQLite FTS5 trigramを初期の全文候補取得に使う。WindowsネイティブのPython 3.14.10/SQLite 3.53.1で基本動作を確認済み（検索品質未評価）。3 Unicodeコードポイント以上の正規化済み検索語は、FTS5のリテラル句として扱いパラメータ化する。引用符等はFTS構文として解釈させず適切にエスケープする。1〜2コードポイントはtrigramに一致しないため、正規化済みタイトル/本文の部分文字列検索を用いる。空語は除外。文字列をSQL/FTS式として直接連結しない。

初期の索引投影は以下の論理構造とする（名前や列の物理実装は同等なら変更可）。

| 投影 | 内容 |
|---|---|
| documents | id, kind, revision, relative_path, checksum, title, type/status, attributes JSON, section情報, 正規化済み検索テキスト |
| tags | document_id, tag |
| source_keys | provider, namespace, kind, external_id, source_id（外部キー一意） |
| refs | document_id, 参照先ID・版・relation種別 |
| item_fts | document_idと正規化済みtitle/bodyのtrigram索引 |
| metadata | index schema version |

FTSは現行Itemのみ。Sourceはdocuments/source_keysに投影し直接read可能。SectionはMarkdown解析による見出し情報を投影し、readは正本から取得する。JSON attributesのスカラー一致はSQLite JSON関数または取得候補に対する型付き比較で実現可能。初期小規模データでは候補の全件比較を許容し、独自属性索引や形態素解析ライブラリを先行追加しない。

FTS5は候補発見のために使用し、候補の最終順位を以下の決定論的な規則で付ける。正規化済みテキストに対するリテラル一致を確認する。候補切り捨てはfilters適用後に行う。

## 4. 初期ランキング

優先順（降順、最後のみID昇順）:

1. ID完全一致（ID比較は元の値）。
2. タイトル完全一致（正規化後のquery全体）。
3. 一致検索語の種類数（titleまたはbody）。
4. タイトルに一致する検索語の種類数。
5. preferred一致条件数。
6. 安定ID。

空queryでは1〜4を適用しない。検索結果には順位と一致語・優先条件の一致数を示せる。BM25の生値を信頼度に変換する必要はない。初期はスコアの正規化、RRF/MMR、ベクトル、Graph探索を実装しない。検索品質は実Agent利用後に評価し、必要ならランキング順序を調整する。

## 5. read入力と取得粒度

idは種別付き永続ID。revision省略時は現行版、指定時は07/08の履歴を解決。readはSQLiteに依存しない。実在しないID/版、解析不能、未対応種別、入力不正を区別する。

| detail | Item | Source |
|---|---|---|
| reference | ID・版・種別・titleのみ。主張なし | ID・版・種別・titleのみ |
| overview | 共通情報、type/status、tags、attributes、source_refs、Statement/Scope/Limitations | 外部識別子、外部版/digest、attributes（本文なし） |
| full | 全メタデータ、参照、全Markdown本文 | 全メタデータと本文 |
| sections | overviewに指定された追加Sectionを含める | 初期非対応 |

sectionsはdetail=sectionsのときのみ非空の見出し名配列を受ける。初期の対象はトップレベルH2、同名の任意節が複数ある場合は該当する全節を文書順に返し、存在しない指定はmissing_sectionsで示す。予約節は07の規則で解析。部分取得でもStatement/Scope/Limitationsを保持し、同一節の本文は二重に返さない。追加節を選択しても適用条件が脱落しないことを優先する。Source本文の部分取得は後続。

fullのPython APIはchecksum、現行/旧版識別を含む。Tool返却では必要な知識情報を一度だけ含め、全文Markdownと同内容の構造化節を二重供給しない。Source参照は版固定のID・revision・relation。Sourceの外部情報詳細は必要時に別readで取得し、暗黙の外部アクセスを行わない。

## 6. search返却

既定はoverview候補。各候補はid、revision、kind、title、detail、順位を含む。overviewの必須情報はreadと同じ。候補の一部が予算でreferenceに降格した場合はdetail=referenceを明示し、主張の断片を返さない。Source refsはoverview以上に含める。Source本文を検索結果に展開しない。

検索応答はstatus（ok/error）、items、retrieval（total_matches、has_more、omitted_count、index_state）、budget（max_tokens、estimated_tokens、count_method、limited）を含む。total_matchesはfilters/検索語適用後、limit/予算適用前の件数。has_moreは未返却候補がある場合（同一候補の詳細不足はdetailで示す）。omitted_countはtotal_matchesとの差。該当なしは正常な空配列。索引エラーは08のとおり正常な該当なしと区別する。MVPのhas_moreは条件変更やlimit増加の判断用でありカーソルを保証しない。

候補の実データは正本から読み取り、索引上のID/revision/checksumと照合する。通常運用は単一書き込み主体の逐次API呼び出し。予期しない不一致は古い主張を返さず08の索引状態/外部変更扱いとする。検索ごとの全件checksum走査は不要。

## 7. 予算契約

初期はモデル固有Tokenizerを依存に追加しない。JSON互換返却のUTF-8シリアライズバイト数を3で割り切り上げた値をestimated_tokensとする（count_method=utf8_bytes_div3）。これは比較・返却制御のための粗い見積もりであり、実トークン上限保証ではない。日本語、数値、記号、モデル差により過大・過小評価する。FX側のModelAccessが全体の実予算を管理する。Phase 4で実計測と比較して必要ならTokenizerへ変更する。

返却のJSONはUnicodeをエスケープしないコンパクトな形式を計測基準とする。メタデータ・参照・整形・応答包絡も概算対象とする。estimated_tokens自体の値による桁数変化は必要なら再計測する。TransportやToolラッパー追加分、入力プロンプトはこの予算に含まない。

searchは順位上位limit件を対象に、まずreferenceを置ける範囲で確保し、その後順位順にoverviewへ拡張する。overviewが一件も入らない場合、最上位候補のoverviewが単独なら入る場合は下位referenceを減らして一件分を確保してよい。budget不足でoverviewが入らなければreferenceを維持。本文・必須条件・評価属性・根拠参照を文字数で切断しない。予算を使い切る必要はない。

readでは指定した粒度が入らなければoverview（full/sectionsの場合）→referenceへ降格し、requested_detail/actual_detailとbudget.limitedを返す。missing_sectionsは実際に確認できた場合のみ返す。referenceも入らない場合はbudget_too_smallを返す。searchでも一致があるのにreferenceを一件も返せない場合はbudget_too_smallと件数を返す。エラー説明や最低限の応答メタデータ自体が極小予算を超える場合はその旨を示す。予算に収まった知識なしと、検索該当なしを区別する。概算制御を厳密なモデル上限と表示しない。

## 8. エラー・受入条件案

初期は入力不正、ID/版なし、文書不正、索引利用不能、外部変更/不整合、budget_too_smallを区別する。詳細なコード体系やTool専用例外階層は不要。Pythonの結果型/例外をTool Adapterが利用しやすいJSONへ変換する。

関連受入: 架空Item数件でID/タイトル、日本語3文字以上と1〜2文字、ASCIIと混在、引用符等のリテラル検索、タグ/属性の必須・優先条件、安定順位、空結果、版指定read、予約節保持、Source版参照、予算降格/不足の明示、索引再構築前後の一致を確認する。検索方式の優位性やトークン厳密上限はこの段階の受入条件にしない。

未検証: 実FXデータにおける検索品質、実モデルでのTool使用とトークン計測、依存ライブラリ互換性。次の0B-4でFX Adapter、条件・評価属性のマッピング、取り込み再開、接続点を設計する。
