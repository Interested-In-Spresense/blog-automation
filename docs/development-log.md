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

### 2026-12-03: ちゃっぴーレビュー後の確認

**実施内容**

ちゃっぴーによるレビュー後、以下の確認項目を実施しました。

1. **絶対パス確認**: ✅ 完了
   - qiita-articles: /home/tomonobu/Work/spresense-workspace2/qiita-articles
   - blog-automation (workspace2): /home/tomonobu/Work/spresense-workspace2/blog-automation
   - blog-automation (Private): /home/tomonobu/Private/kyoumiari/blog-automation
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
