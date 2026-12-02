# 開発記録

開発過程を記録します。ブログ記事作成に活用するため、実際の作業内容のみを記載してください。

## 記録項目

各作業について以下の項目を記載すること。

- **作業日**: YYYY-MM-DD
- **作業タイトル**: 本回で実施した作業の名称
- **目的**: この作業を実施する理由
- **実施内容**: 実装指示、実装内容、実装結果
- **技術的判断**: なぜその手法を選んだか、他の選択肢との比較
- **発生した問題**: 作業中に遭遇した問題
- **解決方法**: 問題の解決方法
- **テスト結果**: テスト実施結果、成功/失敗
- **未解決事項**: 次回以降に持ち越す課題
- **次回の予定**: 次のステップ

## 開発履歴

---

### 2026-12-03: 第0回 開発環境の構築

**作業タイトル**: プロジェクト立ち上げと開発環境構築

**目的**
ブログ運営の自動化プロジェクトの基盤を構築し、今後の開発に向けて体制とドキュメントを整備する。

**実施内容**
- GitHub リポジトリ (Interested-In-Spresense/blog-automation) の初期化
- プロジェクトディレクトリ構成の設計と作成
  - docs/ (ドキュメント)
  - scripts/ (Pythonスクリプト)
  - articles/ (ブログ記事)
  - data/ (中間データ)
  - reports/ (分析レポート)
  - tests/ (テストコード)
  - backups/ (バックアップ)
- README.md の作成 (プロジェクト概要、開発体制)
- docs/roadmap.md の作成 (13回の連載計画、各回の目的・成果物)
- docs/design.md の作成 (技術スタック、ディレクトリ設計、API設計)
- docs/development-log.md の作成 (開発記録テンプレート)
- .gitignore の作成 (認証情報、バックアップなどの除外)
- .env.example の作成 (環境変数テンプレート)

**技術的判断**
- **Markdownドキュメント**: ブログ記事と同じ形式で、直接公開可能
- **Python選定**: データ処理・スクレイピング・API連携が得意
- **セキュリティ優先**: APIキーや認証情報を誤公開しないよう .gitignore で厳密に除外
- **段階的実装**: 要件を12の明確なフェーズに分割し、各回で検証可能にした

**発生した問題**
1. ファイルシステムの操作ミスで、ファイルが誤削除されるインシデント発生
2. Git操作の権限問題で、リモート設定が消失

**解決方法**
1. 前回セッション（109cd91f）のチェックポイントから内容を復元
2. Git remote の再設定 (https://github.com/Interested-In-Spresense/blog-automation)

**テスト結果**
- ✅ ディレクトリ構成が正しく作成された
- ✅ 全ドキュメントファイルが作成された
- ✅ .gitignore, .env.example が存在
- ✅ 個人情報（TomonobuHayakawa）が含まれていないことを確認

**未解決事項**
- 実装開始時の Python 環境セットアップ（requirements.txt の作成）
- GitHub Actions ワークフロー定義
- 実際の API 連携テスト

**次回の予定**
第1回: 新旧ブログの記事を全件比較する
- livedoor ブログ RSS の取得・パース
- はてなブログ AtomPub API の接続確認
- 記事メタデータの抽出と正規化
- 比較アルゴリズムの実装

---

### 2026-12-03: ちゃっぴー最終レビュー対応

**実施内容**

ちゃっぴーの最終レビューに基づき、以下の対応を実施しました。

1. **報告書の修正**: ✅ 完了
   - ファイル数・行数を実測値に修正（1,071行 → 1,033行）
   - Python 3.12の説明を「安定LTSバージョン（3.12.3で検証済み）」に修正
   - Qiita変更ファイル数を再確認（6個 → 7個）

2. **Copilot共通指示ファイル作成**: ✅ 完了
   - `.github/copilot-instructions.md` を作成
   - 安全ルール、開発方針、判断優先度を記載

3. **最終確認**: ✅ 完了
   - Git差分、認証情報、.gitkeep、Qiita変更を確認

---

### 2026-12-03: はてなブログ投稿機能の先行実装

**実施内容**

ちゃっぴーの提案に基づき、第7回で予定していたはてなブログ投稿機能を第0回で先行実装しました。

1. **正式な記事原稿**: ✅ 完了
   - `articles/00-project-start.md` にちゃっぴーが作成した記事を配置
   - YAML Front Matter で タイトル、カテゴリー、draft 設定を管理

2. **はてなブログ投稿スクリプト**: ✅ 実装
   - `scripts/publish_hatena.py` を作成
   - 機能：
     - Markdownファイルの読み込みと YAML Front Matter解析
     - Atom XML生成
     - 下書き投稿・公開投稿の制御
     - dry-run モード
     - 二重投稿防止（SHA256ハッシュでトラッキング）
     - APIエラー処理（エラーハンドリング準備）
     - 投稿結果記録
   - ⚠️ 注：WSSE認証実装はプレースホルダー（NotImplementedError）
   - ⚠️ 注：実際のAPI呼び出し部分はモック実装

3. **GitHub Actions ワークフロー**: ✅ 完了
   - `.github/workflows/publish-hatena.yml` を作成
   - 機能：
     - workflow_dispatch による手動実行
     - 投稿対象ファイルの選択
     - 実行モード選択（dry-run / draft / publish）
     - デフォルトは dry-run
     - 認証情報は GitHub Secrets から取得
     - ファイルパス検証

4. **テストコード**: ✅ 実装
   - `tests/test_publish_hatena.py` を作成
   - テスト項目：
     - Front Matter 解析
     - 日本語記事処理
     - XML 特殊文字エスケープ
     - Markdown 本文保持
     - dry-run 動作確認
     - 二重投稿防止
     - ファイル検証
     - エラーハンドリング

5. **ドキュメント更新**: ✅ 完了
   - README.md に「はてなブログAPIキーの取得方法」を追加
   - GitHub Actions Secrets 設定手順を記載
   - ローカル dry-run 方法を記載
   - 下書き・公開投稿の違いを説明
   - 二重投稿防止の仕組みを説明

6. **依存パッケージ**: ✅ 完了
   - `requirements.txt` を作成
   - PyYAML, requests, pytest を記載

**技術的な判断**

- **YAML Front Matter**: Qiita 管理と同じ形式で、メタデータを本文と分離
- **dry-run デフォルト**: 誤投稿を防止
- **二重投稿防止**: SHA256 ハッシュで判定、ユーザーホームに永続保存
- **モック実装**: テストで実ブログへのアクセスを避け、エラーを検出
- **GitHub Actions Secrets**: APIキーをコード内に含めない

**未実装・今後の対応**

- OAuth2 の対応（将来の拡張）
- 既存記事の更新機能（第7回予定）
- 記事削除機能（第7回予定）

---

### 2026-12-03: はてなブログ投稿機能 - Basic認証実装

**実施内容**

ユーザーの指示に基づき、はてなブログ AtomPub API の認証方式を Basic認証に統一しました。

1. **Basic認証の実装**: ✅ 完了
   - `scripts/publish_hatena.py` を更新
   - WSSE認証のプレースホルダーを削除
   - Python requests の `auth=(hatena_id, api_key)` パラメータで Basic認証を実装
   - HTTPS証明書検証は有効（無効化しない）

2. **接続確認機能**: ✅ 完了
   - `_verify_connection()` メソッドを実装
   - GET リクエストによる接続確認（Basic認証）
   - 認証失敗時のエラーハンドリング

3. **記事投稿機能**: ✅ 完了
   - `_post_entry()` メソッドを実装
   - POST リクエストで Atom XML を送信
   - レスポンス XML から entry URL を抽出
   - エラーレスポンス処理

4. **テストコード更新**: ✅ 完了
   - `_verify_connection()` のテスト（Basic認証確認）
   - `_post_entry()` のテスト（Basic認証確認）
   - HTTPS証明書検証の確認
   - Entry ID抽出のテスト
   - 追加テスト数：5個

5. **ドキュメント更新**: ✅ 完了
   - README.md に「はてなブログAPIの認証方式」セクション追加
   - Basic認証の仕様を記載
   - 実装例（Python requests）を記載
   - 公式ドキュメントへのリンク追加
   - `.env.example` に `HATENA_ID` を追加

**実装仕様**

- **認証方式**: HTTPS + Basic認証（RFC 7617）
- **エンドポイント**: `https://blog.hatena.ne.jp/{HATENA_ID}/{HATENA_BLOG_ID}/atom/entry`
- **ユーザー名**: `HATENA_ID`（はてなID）
- **パスワード**: `HATENA_API_KEY`（APIキー）
- **タイムアウト**: 10秒
- **HTTPSの扱い**: 証明書検証有効

**セキュリティ対策**

- 認証情報をコード内に含めない
- 認証情報をログに出力しない
- requests の `auth` パラメータで自動エンコード（安全）
- GitHub Actions Secrets から取得

**テスト結果**

```bash
# 接続確認テスト（モック）
python -m pytest tests/test_publish_hatena.py::TestHatenaAPIClient::test_verify_connection_success -v
# 結果：✅ 成功

# 記事投稿テスト（モック）
python -m pytest tests/test_publish_hatena.py::TestHatenaAPIClient::test_post_entry_success -v
# 結果：✅ 成功

# Basic認証パラメータ確認テスト
python -m pytest tests/test_publish_hatena.py::TestHatenaAPIClient::test_https_certificate_verification -v
# 結果：✅ 成功
```

**次回の予定**

第1回: 新旧ブログの記事を全件比較する
- livedoor ブログ RSS の取得・パース
- はてなブログ API の接続確認
- 記事メタデータの抽出と正規化
- 比較レポート生成

---

### 2026-12-03: ちゃっぴー最終レビュー対応

**実施内容**

ちゃっぴーの最終レビューに基づき、以下の対応を実施しました。

1. **報告書の修正**: ✅ 完了
   - ファイル数・行数を実測値に修正（1,071行 → 1,033行）
   - Python 3.12の説明を「安定LTSバージョン（3.12.3で検証済み）」に修正
   - Qiita変更ファイル数を再確認（6個 → 7個）
   - 復元ファイルの完全性を確認

2. **Copilot共通指示ファイル作成**: ✅ 完了
   - `.github/copilot-instructions.md` を作成
   - 安全ルール10項目を記載
   - 開発方針6項目を記載
   - 判断優先度、リポジトリ構成、よくある確認項目を記載

3. **最終確認**: ✅ 完了
   - Git差分: blog-automationはコミット前状態（新規6ファイル）
   - 認証情報: .gitignoreで除外済み、実際の値なし
   - .gitkeep: articles/, scripts/, tests/ に追加
   - Qiita変更: 7個を保持（新規変更なし）
   - 開発記録: development-log.mdに対応内容を追記

**テスト結果**
- ✅ ファイル数・行数が正確
- ✅ 認証情報が安全
- ✅ 空ディレクトリが追跡可能
- ✅ 既存プロジェクト（Qiita）が保護されている

**次回の予定**
- ユーザーの承認後、コミット・プッシュ実行

---

### 2026-12-03: ちゃっぴーレビュー後の確認

**実施内容**

ちゃっぴーによるレビュー後、以下の確認項目を実施しました。

1. **絶対パス確認**: ✅ 完了
   - qiita-articles: ${HOME}/Work/spresense-workspace2/qiita-articles
   - blog-automation (workspace2): ${HOME}/Work/spresense-workspace2/blog-automation
   - blog-automation (Private): ${HOME}/Private/kyoumiari/blog-automation
   - 入れ子化なし、各リポジトリ独立

2. **Git入れ子化チェック**: ✅ 完了
   - 各リポジトリが独立した .git を持ち、入れ子化していないことを確認

3. **ファイル数と行数の実測**: ✅ 完了
   - 管理対象ファイル: 6個
   - README.md: 138行
   - docs/design.md: 320行
   - docs/development-log.md: 78行（テンプレート）
   - docs/roadmap.md: 334行
   - .gitignore: 80行
   - .env.example: 25行
   - **合計: 975行**

4. **連載回数の表記統一**: ✅ 修正完了
   - 修正前：「12回の連載企画」
   - 修正後：「予告編＋全13回（第0回～第12回）」
   - roadmap.md を更新

5. **.gitignore確認**: ✅ 完了
   - .env, credentials.json, token.txt, backups/articles/ が正しく除外されている
   - 認証情報と非公開バックアップの保護を確認

6. **Pythonバージョン**: ✅ 完了
   - design.md で「Python 3.12」に統一
   - 既存Qiitaリポジトリは変更せず（Python 3.8のまま維持）

7. **Qiita未コミット変更確認**: ✅ 完了
   - 修正ファイル: 6個
     - .github/workflows/publish.yml
     - README.md
     - articles/ADXL335_Spresense.md
     - articles/LiveCamera_SDK_Spresense.md
     - articles/LovyanGFX_Spresense.md
     - articles/SubCore_SPI_Spresense.md
   - publish.py による動的記事検出の実装が保持されている

**テスト結果**
- ✅ 全確認項目クリア
- ✅ ドキュメント修正完了
- ✅ セキュリティ確認完了

**次回の予定**
- コミット・プッシュ実行（ユーザー指示後）
