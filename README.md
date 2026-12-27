# ちゃっぴーと一緒にブログ運営を自動化してみる

## 1. プロジェクトの背景

ChatGPT（以下、ちゃっぴー）と共同で、ブログ運営の自動化プロジェクトを開始します。

既存のGitHubリポジトリを活用し、ブログの移行、記事の品質改善、技術リンク集の更新、記事投稿の自動化を段階的に実現します。

今回の作業は第0回として、プロジェクトの基盤を構築することを目的とします。

## 2. 関連URL

- GitHubリポジトリ
  [https://github.com/Interested-In-Spresense/qiita-articles](https://github.com/Interested-In-Spresense/qiita-articles)
- 旧ブログ（livedoor）
  [https://spresense.livedoor.blog/](https://spresense.livedoor.blog/)
- 新ブログ（はてなブログ）
  [https://spresense.hatenablog.com/](https://spresense.hatenablog.com/)
- Spresense技術リンク集
  [https://spresense.livedoor.blog/archives/35066691.html](https://spresense.livedoor.blog/archives/35066691.html)
- プロジェクトの連載予告記事
  [https://spresense.hatenablog.com/entry/2026/12/02/093929](https://spresense.hatenablog.com/entry/2026/12/02/093929)
- 移行後の文字色に問題がある記事の例
  [https://spresense.hatenablog.com/entry/40371224](https://spresense.hatenablog.com/entry/40371224)

## 3. プロジェクトの要求仕様

以下の機能を段階的に実現する。

1. livedoorブログとはてなブログの記事を全件比較する。
2. 移行済み・未移行の記事を特定する。
3. 新旧ブログの記事URL対応表を作成する。
4. 画像リンクの異常や旧ブログへの依存を検出する。
5. 移行済み記事の文字色や表示崩れを自動検出する。
6. 問題のある記事のHTMLを安全に修正する。
7. はてなブログの記事をGitHubで管理する。
8. AtomPub APIによる記事の投稿・更新を実現する。
9. Spresense技術リンク集をGitで管理する。
10. 技術リンク集の更新とリンク切れ検査を自動化する。
11. livedoorブログからはてなブログへの自動ジャンプを実現する。
12. 一連の開発過程をブログの連載記事として公開する。

## 4. 基本方針

- 既存のQiita記事管理機能を壊さないこと。
- 現在のはてなブログのテーマやデザインを変更しないこと。
- 表示上の問題は、原則として記事本文のHTMLを修正することで解決すること。
- 記事の文章、画像、ソースコード、意図的な装飾は可能な限り維持すること。
- 正常な記事は変更しないこと。
- 記事の変更前にはバックアップを取得すること。
- 自動修正の前後で差分を確認できること。
- ブログへの書き込み処理は、原則としてdry-runを標準とすること。
- APIキーや認証情報をGitにコミットしないこと。
- 既存の記事URLを可能な限り維持すること。
- できるだけ無料で利用できる技術を採用すること。
- ドキュメントは日本語で記述すること。
- 手作業を最小限にすること。

## 5. ディレクトリ構成

```
blog-automation/
├── README.md
├── docs/
│   ├── roadmap.md
│   ├── design.md
│   └── development-log.md
├── articles/
├── scripts/
├── data/
├── reports/
├── tests/
├── backups/
├── .gitignore
└── .env.example
```

## 6. 開発体制

| 役割 | 担当 | 責任 |
|---|---|---|
| プロジェクトオーナー | ユーザー | 最終判断、ブログ公開 |
| 企画・設計 | ChatGPT | 要求整理、設計、実装指示、レビュー |
| 実装・テスト | GitHub Copilot | リポジトリ調査、実装、テスト、開発記録 |

## 7. 開発状況

- **第0回**: 開発環境の構築（進行中）
  - ディレクトリ構成の作成
  - ドキュメントの作成
  - 認証情報管理の設定

## 8. 今後の予定

- 第1回: 新旧ブログの記事を全件比較する
- 第2回: 新旧ブログの記事URL対応表を作成する
- 以降、全12回の連載を予定

詳細は [docs/roadmap.md](docs/roadmap.md) を参照してください。

## 9. 使用技術

- **言語**: Python 3.8+
- **スクレイピング**: Beautiful Soup, Playwright
- **ブログAPI**: はてなブログ AtomPub API
- **形式**: JSON, YAML, Markdown
- **CI/CD**: GitHub Actions
- **ドキュメント**: Markdown

詳細は [docs/design.md](docs/design.md) を参照してください。

## 10. 設定方法

### 環境変数の設定

`.env.example` を参考に `.env` ファイルを作成してください。

```bash
cp .env.example .env
# .env を編集して認証情報を設定
```

## 10. 設定方法

### 環境変数の設定

`.env.example` を参考に `.env` ファイルを作成してください。

```bash
cp .env.example .env
# .env を編集して認証情報を設定
```

### はてなブログAPIキーの取得

1. [はてなブログの設定画面](https://blog.hatena.ne.jp/my/config/detail)を開く
2. 「AtomPub」セクションを探す
3. APIキーを確認またはリセット

### GitHub Actions Secretsの設定

リポジトリの Settings → Secrets and variables → Actions で以下を設定：

- `HATENA_ID`: はてなID
- `HATENA_API_KEY`: APIキー（基本認証用）
- `HATENA_BLOG_ID`: ブログID（例：spresense.hatenablog.com）

### はてなブログAPIの認証方式

このプロジェクトでは、はてなブログの AtomPub API に対して **Basic認証** を使用します。

**仕様**:
- 認証方式：HTTPS + Basic認証
- ユーザー名：`HATENA_ID`（はてなID）
- パスワード：`HATENA_API_KEY`（APIキー）
- エンドポイント：`https://blog.hatena.ne.jp/{HATENA_ID}/{HATENA_BLOG_ID}/atom/entry`
- HTTPS証明書検証：有効（無効化しない）

**実装例（Python requests）**:
```python
response = requests.get(
    "https://blog.hatena.ne.jp/user_id/blog.hatenablog.com/atom/entry",
    auth=("user_id", "api_key")
)
```

詳細は [はてなブログ AtomPub API ドキュメント](https://developer.hatena.ne.jp/ja/documents/blog/apis/atom/) を参照してください。

### ローカルでのdry-run

```bash
# 環境変数を設定
export HATENA_ID="your_hatena_id"
export HATENA_API_KEY="your_api_key"
export HATENA_BLOG_ID="spresense.hatenablog.com"

# dry-run 実行（ブログへの書き込みなし、接続確認のみ）
python scripts/publish_hatena.py articles/00-project-start.md --mode dry-run
```

### GitHub Actionsでの投稿

1. GitHub リポジトリの「Actions」タブを開く
2. 「Publish to Hatena Blog」を選択
3. 「Run workflow」をクリック
4. 以下を入力：
   - Article File: `00-project-start`（拡張子なし）
   - Mode: `dry-run` / `draft` / `publish` から選択
5. 実行

### 下書き投稿と公開投稿の違い

- **dry-run**: ブログへの書き込みは行わない。接続確認と記事の検証のみ
- **draft**: 下書きとして投稿。はてなブログで非公開
- **publish**: 公開投稿。ブログに表示される

**重要**: 公開投稿は `publish` を明示的に指定した場合のみ実行されます。自動公開は行われません。

### 投稿結果の確認

GitHub Actions の実行ログで、投稿された記事のURLが表示されます。

ログから以下の情報を確認できます：

- 投稿が成功したかどうか
- 記事のURL
- エラーメッセージ（失敗時）

### 二重投稿を防止する仕組み

投稿済み記事の情報は、ユーザーのホームディレクトリの `.blog_automation/published_articles.json` に保存されます。

同じ内容の記事を再度投稿しようとすると、自動的に中止されます。

**ファイル**: `~/.blog_automation/published_articles.json`

このファイルは Git 管理外です。

### セキュリティ

`.gitignore` により以下のファイルは自動的に除外されます：

- `.env` (認証情報)
- `credentials.json` (ブログAPI認証)
- `backups/articles/` (バックアップ)
- キャッシュファイル

**注意事項**:
- APIキーを Git リポジトリにコミットしない
- GitHub Actions Secrets に登録して、ワークフローから参照する
- ローカル開発時は `.env` ファイルを作成し、`.gitignore` で除外する
- ログ出力に認証情報が含まれないように注意する

## 11. ライセンス

このプロジェクトはブログ記事の自動化を目的としています。

---

## Phase 4: 移行済みブログ記事の自動検査

### 概要

移行済み記事の内容と表示上の問題を自動検査し、修正すべき記事の一覧を生成します。

### 利用方法

#### ローカルでの試行実行

```bash
# 少数記事（10件）で試行
python scripts/inspect_migrated_articles.py --mapping data/article-url-mapping.json --limit 10

# 枝番付きURLの候補も含める
python scripts/inspect_migrated_articles.py --mapping data/article-url-mapping.json --limit 10 --include-review

# 全記事を検査
python scripts/inspect_migrated_articles.py --mapping data/article-url-mapping.json --all
```

#### GitHub Actionsでの実行

1. GitHub リポジトリの「Actions」タブを開く
2. 「Inspect Migrated Articles」を選択
3. 「Run workflow」をクリック
4. 以下を入力：
   - **Mode**: `sample` または `all`
   - **Sample limit**: 試行数（`sample` モード時）。デフォルト10
   - **Include needs_review**: 枝番付きURLの候補も検査対象に含めるか（デフォルト false）
5. 実行

### 出力ファイル

検査結果は以下のファイルに保存されます：

| ファイル | 形式 | 用途 |
|---|---|---|
| `data/article-inspection.json` | JSON | 機械処理用。全検査結果データ |
| `data/article-inspection.csv` | CSV | Excel等での確認。記事ごと1行 |
| `data/article-inspection-issues.csv` | CSV | 問題候補の一覧。修正対象の絞り込み用 |
| `reports/article-inspection-report.md` | Markdown | 人が確認するレポート |

### 検査項目

- **タイトル**: 旧ブログと新ブログでの一致
- **本文**: 文字数、完全一致の確認。大幅な減少を検出
- **画像**: 枚数、URL、旧ブログサーバー参照
- **リンク**: 旧ブログ内部リンク、外部リンク
- **コード**: ブロック数、行数、欠落候補
- **文字色**: スタイル属性、読みにくい色指定
- **iframe/埋め込み**: 旧サービス参照の検出

### 検査結果の分類

各記事は以下のいずれかに分類されます：

| ステータス | 意味 |
|---|---|
| `no_issue_detected` | 実施した検査で問題を検出しなかった |
| `needs_review` | 1件以上の問題候補を検出した |
| `fetch_error` | 記事HTMLの取得に失敗した |
| `parse_error` | 本文領域の解析に失敗した |

### テスト

```bash
# ユニットテスト実行
pytest tests/test_inspect_migrated_articles.py -v

# カバレッジ確認
pytest tests/test_inspect_migrated_articles.py --cov=scripts/article_inspector
```

### トラブルシューティング

#### 「article-url-mapping.json not found」エラー

Phase 3 で URL 対応表が生成されていません。先に以下を実行してください：

```bash
python scripts/fetch_livedoor.py
python scripts/fetch_hatena.py
python scripts/generate_url_mapping.py
```

#### ネットワークアクセス不可

ローカル環境がインターネットにアクセスできない場合は、GitHub Actions での実行をお試しください。

---

## 12. お問い合わせ

プロジェクトに関するご質問やご提案は GitHub Issues でお願いします。
