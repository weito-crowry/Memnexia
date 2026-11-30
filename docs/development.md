# 開発環境

WindowsネイティブのPython 3.14とuvを使います。依存関係と開発ツールは `pyproject.toml` と追跡対象の `uv.lock` で管理します。

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --version
uv run pytest
uv run python -c "import memnexia"
```

`uv run pytest --version` はpytestの導入確認です。`uv run pytest` は `tmp_path` と架空データを使う関連テスト一式を実行します。READMEの例も一時Workspaceで実行できます。

## Pythonファイルのサイズ確認

両チェッカーは作業ツリーではなくGit indexのstage-0 blobを判定します。未追跡・未stageの新規ファイルは対象外なので、検査前に対象ファイルを `git add` してください。`.gitattributes` でPythonファイルをLFに固定しています。

```powershell
uv run python scripts/check_python_module_size.py --check
uv run python scripts/check_test_module_size.py --check
```

`src/**` と `scripts/**` のPythonファイル（testsを除く）は65,536 bytesまたは1,500 physical LOCを超えると失敗します。LOCはstage-0 blobに対する `len(data.splitlines())` で数え、空ファイルは0行です。

`tests/**/test_*.py` は50,000 bytes以上で責務レビュー、100,000 bytes以上で詳細レビューの承認が必要です。未承認ファイルはチェックに失敗します。サイズだけを理由に機械的な分割は要求しません。承認例外は現在ありません。将来必要になった場合は、レビュー後に `scripts/check_test_module_size.py` の `APPROVED_TEST_REVIEWS` に対象パスと承認レベルを追加します。

これらは手動実行のローカルチェックです。CIやGit hookは設定していません。
