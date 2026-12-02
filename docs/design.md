# 技術設計書

## 1. 全体アーキテクチャ

ブログ運営の自動化を実現するため、以下の層から構成されるシステムを設計します。

```
┌─────────────────────────────────────────┐
│   自動化・CI/CD層                      │
│  (GitHub Actions, Scheduled Tasks)     │
└────────────┬────────────────────────────┘
             │
┌────────────▼────────────────────────────┐
│   業務ロジック層                       │
│  (Python Scripts, Analysis, Reports)   │
└────────────┬────────────────────────────┘
             │
┌────────────▼────────────────────────────┐
│   API・データアクセス層                │
│  (Blog APIs, Web Scraping, File I/O)   │
└────────────┬────────────────────────────┘
             │
┌────────────▼────────────────────────────┐
│   外部サービス層                       │
│  (livedoor, Hatena, GitHub)            │
└─────────────────────────────────────────┘
```

## 2. 使用技術スタック

### 2.1 言語・フレームワーク

- **Python 3.12**
  - データ処理、スクリプト作成の中核言語
  - Pip + requirements.txt による依存管理

### 2.2 ライブラリ

#### スクレイピング・HTML処理
- **Beautiful Soup 4**
  - HTML/XMLの解析と操作
  - 記事内容の抽出、HTML修正に使用

- **Playwright (Future)**
  - ヘッドレスブラウザ
  - 画像レンダリング、スクリーンショット取得
  - JavaScript実行が必要な場合に対応
  - 表示品質の自動検査に使用

#### Web・API通信
- **requests**
  - HTTP通信（GET/POST）
  - ブログAPIへのアクセス

#### データ処理・形式
- **PyYAML**
  - 設定ファイルの読み込み
  - メタデータの構造化

- **pandas (Future)**
  - CSV/Excel の読み書き
  - データ分析

#### ロギング・デバッグ
- **logging** (標準)
  - 処理のログ記録
  - デバッグ情報の出力

#### テスト
- **pytest (Future)**
  - ユニットテスト
  - CI/CDパイプラインでの実行

### 2.3 外部API・サービス

#### livedoor ブログ
- RSS フィード : https://spresense.livedoor.blog/index.rdf
- Web スクレイピング (必要に応じて)

#### はてなブログ
- **AtomPub API**
  - 記事の取得: GET /atompub/feeds/blog/entries
  - 記事の作成: POST /atompub/feeds/blog/entries
  - 記事の更新: PUT /atompub/feeds/blog/entries/{id}
  - 記事の削除: DELETE /atompub/feeds/blog/entries/{id}
  - 認証: Wsse または OAuth2

#### GitHub
- REST API v3
  - Commits, PRs, Issues の操作
  - GitHub Actions による自動実行

### 2.4 CI/CD

- **GitHub Actions**
  - ワークフロー定義: .github/workflows/*.yml
  - トリガー: 手動実行、定期実行 (cron)、Push イベント
  - 環境変数: GitHub Secrets で管理

## 3. ディレクトリ・ファイル設計

```
blog-automation/
├── README.md                           # プロジェクト概要
├── docs/
│   ├── roadmap.md                      # 連載計画
│   ├── design.md                       # 本ファイル：技術設計書
│   └── development-log.md              # 開発記録
├── articles/                           # ブログ記事（Markdown）
│   ├── 20261203_blog_automation_1.md   # 例：第1回記事
│   └── ...
├── scripts/                            # Pythonスクリプト
│   ├── __init__.py
│   ├── fetch_livedoor.py               # livedoor ブログ記事取得
│   ├── fetch_hatena.py                 # はてなブログ記事取得
│   ├── compare_blogs.py                # ブログ記事比較
│   ├── detect_broken_images.py         # 画像リンク検査
│   ├── detect_display_issues.py        # 表示品質検査
│   ├── fix_html.py                     # HTML修正
│   ├── publish_to_hatena.py            # 記事投稿・更新
│   ├── manage_links.py                 # リンク集管理
│   ├── check_broken_links.py           # リンク切れ検査
│   └── utils.py                        # 共通ユーティリティ
├── data/                               # 中間データ
│   ├── livedoor_articles.json          # livedoor 記事メタデータ
│   ├── hatena_articles.json            # はてなブログ記事メタデータ
│   └── ...
├── reports/                            # 分析結果レポート
│   ├── blog-comparison.json            # 記事比較結果
│   ├── url-mapping.csv                 # URL対応表
│   ├── image-link-analysis.json        # 画像リンク分析
│   ├── display-issues.json             # 表示品質問題
│   └── ...
├── tests/                              # テストコード
│   ├── __init__.py
│   ├── test_*.py                       # 各スクリプトのテスト
│   └── fixtures/                       # テストデータ
├── backups/                            # バックアップ
│   ├── articles/                       # 記事バックアップ
│   └── ...
├── .github/
│   └── workflows/                      # GitHub Actions
│       ├── check-links.yml             # リンク切れ検査
│       └── publish.yml                 # 記事投稿自動化
├── .gitignore                          # Git 除外設定
├── .env.example                        # 環境変数テンプレート
└── requirements.txt                    # Python 依存パッケージ
```

## 4. 主要スクリプト設計

### 4.1 fetch_livedoor.py

**目的**: livedoor ブログから記事情報を取得

**入力**
- ブログURL
- 認証情報（不要）

**処理フロー**
1. RSS フィード取得
2. 記事メタデータ抽出
3. 記事本文スクレイピング（必要に応じて）
4. JSON形式で保存

**出力**
- data/livedoor_articles.json

### 4.2 fetch_hatena.py

**目的**: はてなブログから記事情報をAPI経由で取得

**入力**
- ブログID
- APIキー
- 認証情報

**処理フロー**
1. AtomPub API接続
2. 記事一覧取得
3. 各記事の詳細取得
4. JSON形式で保存

**出力**
- data/hatena_articles.json

### 4.3 compare_blogs.py

**目的**: livedoor と はてなブログの記事を比較

**入力**
- data/livedoor_articles.json
- data/hatena_articles.json

**処理フロー**
1. 記事メタデータの正規化
2. タイトル・URL・公開日でマッチング
3. 移行済み・未移行を分類
4. レポート生成

**出力**
- reports/blog-comparison.json
- reports/url-mapping.csv

## 5. 記事表示品質改善フロー

以下の10ステップで表示品質問題を検出・修正します。

### ステップ1: 記事HTMLの取得
- はてなブログのAPI経由で記事HTMLを取得
- 見出し、本文、画像、リンクを分離

### ステップ2: ブラウザによる実際の表示確認
- Playwrightでヘッドレスブラウザを起動
- 記事ページを開く
- 完全にレンダリングされるまで待機

### ステップ3: 文字色と背景色のコントラスト検査
- CSSから色情報を抽出
- WCAG ガイドラインに基づいてコントラスト比を計算
- 問題箇所を特定

### ステップ4: 問題箇所の抽出
- Beautiful Soupでドキュメントツリーを走査
- コントラスト不足、透視性の問題がある要素を検出
- 位置・色情報をリスト化

### ステップ5: 修正候補の生成
- 各問題について複数の修正案を提示
- 文字色の変更、背景色の変更、透視度調整など

### ステップ6: 修正前後のHTML差分確認
- 修正前のHTML をバックアップ
- 修正後のHTML と差分表示
- 意図しない変更がないか確認

### ステップ7: スクリーンショットによる比較
- 修正前のスクリーンショット取得
- 修正後のスクリーンショット取得
- 差分をハイライト表示

### ステップ8: 人間による承認
- 修正内容をレビュー
- 承認/却下の判定
- 修正案の微調整

### ステップ9: APIによる記事更新
- 承認された修正をはてなブログAPIで送信
- Dry-runモード で検証
- 本番実行

### ステップ10: 更新後の検証とロールバック
- 修正後の記事を再度取得して検証
- 表示品質が改善されたか確認
- 問題があれば自動ロールバック

## 6. セキュリティ・認証設計

### 6.1 認証情報管理

- **.env ファイル**
  - APIキー、パスワード、トークンを記載
  - .gitignore で自動除外
  - 本番環境では GitHub Secrets を使用

- **認証情報の種類**
  - はてなブログ AtomPub API キー
  - livedoor ブログの認証情報（必要に応じて）
  - GitHub Personal Access Token
  - Proxy 設定

### 6.2 安全な API呼び出し

- HTTPS 通信の強制
- APIレート制限への対応
- エラーハンドリング・リトライ機構
- ログ出力時の認証情報マスキング

### 6.3 データ保護

- バックアップの暗号化（将来実装）
- 本番環境と開発環境の分離
- 履歴の保持と監査ログ

## 7. エラーハンドリング

### 7.1 リトライ戦略

```python
max_retries = 3
retry_delay = 2  # seconds
backoff_factor = 2  # exponential backoff
```

### 7.2 ロギング

- INFO: 正常系の処理進捗
- WARNING: リトライが必要な状況
- ERROR: 処理失敗の詳細
- DEBUG: 変数値などの詳細情報

### 7.3 ロールバック機能

- 記事修正時は修正前を自動バックアップ
- 修正失敗時は自動ロールバック
- ユーザーによる手動ロールバック機能

## 8. 今後のスケーラビリティ

- **クラウド化**: AWS Lambda, Cloud Functions への対応
- **キューイング**: Celery などの非同期処理導入
- **データベース**: SQLite → PostgreSQL への移行
- **キャッシング**: Redis を使用した結果キャッシュ
- **監視**: CloudWatch, Datadog などでの監視

## 9. 相互参照

- 実装: docs/development-log.md
- スケジュール: docs/roadmap.md
- プロジェクト概要: README.md
