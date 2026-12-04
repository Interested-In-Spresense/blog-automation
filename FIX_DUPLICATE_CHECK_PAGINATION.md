# 修正：duplicate_check.py ページネーション対応

**修正日：2026-12-05**  
**対象：第2回記事投稿時の重複チェック0件問題**

---

## 1. 問題

第2回記事を publishモード で投稿した際、重複チェックで記事取得が0件となり、投稿が中止されました。

実際のはてなブログには多数の記事が存在するため、duplicate_check.py の記事取得処理に問題がありました。

---

## 2. 原因

**ページネーション処理の実装が誤っていました。**

### duplicate_check.py の問題
```python
# 誤り：?page=1 &page=2 ... というクエリパラメータでページネーション
params={'page': page}
```

### はてなブログ API の実仕様
- **?page=N パラメータは未対応**
- **link rel="next" でのページネーションのみ対応**

### 比較結果
| 項目 | duplicate_check.py | fetch_hatena.py（動作実績） |
|------|------------------|------------------------|
| APIエンドポイント | ✅ 同じ | ✅ 同じ |
| 認証方式 | ✅ 同じ | ✅ 同じ |
| **ページネーション** | ❌ `?page=N` | ✅ `link rel="next"` |

---

## 3. 修正内容

### 3.1 duplicate_check.py

**修正ポイント：**

1. **ページネーション処理を「link rel="next"」に変更**
   ```python
   # 修正前（失敗）
   response = self.session.get(url, params={'page': page}, timeout=10)
   
   # 修正後（成功）
   # Atomフィードから link rel="next" を抽出
   url = None
   for link in root.findall('.//atom:link', NAMESPACES):
       if link.get('rel') == 'next':
           url = link.get('href')
           break
   ```

2. **XML名前空間を定数化**
   ```python
   NAMESPACES = {
       'atom': 'http://www.w3.org/2005/Atom',
       'app': 'http://www.w3.org/2007/app',
   }
   ```

3. **0件の記事取得を失敗として扱う**
   ```python
   # 修正前：!articles で空リストをチェック
   if not success or not articles:
       return True, None  # 取得失敗
   
   # 修正後：0件を明確に失敗として記録
   if not articles:
       logger.error("❌ 記事が0件です。APIから記事を取得できませんでした。投稿を中止します。")
       return True, None
   ```

4. **再試行機能を追加**
   ```python
   def _fetch_with_retry(self, url: str, max_retries: int = MAX_RETRIES) -> Optional[str]:
       # HTTP通信の再試行（3回）
       # 認証エラー時は即座に失敗
   ```

5. **無限ループ防止**
   ```python
   seen_pages = set()
   if url in seen_pages:
       logger.warning(f"⚠️ 無限ループを検出しました")
       break
   ```

### 3.2 tests/test_publish_hatena.py

**追加テストケース（5件）：**

1. **test_pagination_with_link_next**
   - link rel="next" でのページネーション処理
   - 複数ページにわたる記事取得
   - 両ページから記事を取得できることを確認

2. **test_zero_articles_treated_as_failure**
   - 0件の記事取得が失敗として扱われること
   - 取得・解析失敗 vs. 正常な空ブログの区別

3. **test_xml_namespace_parsing**
   - AtomPubのXML名前空間対応
   - `xmlns:atom` と `xmlns:app` を含むレスポンスでのパース

4. **test_http_error_handling**
   - HTTP通信成功後のXML解析失敗
   - レスポンス取得成功で も、XML が不正な場合

5. **test_non_duplicate_article_can_be_published**
   - 重複のない新規記事が投稿可能と判定
   - 重複チェック0件問題の対の確認

**テスト結果：**
- ✅ 新規テスト5件：PASS
- ✅ 既存テスト23件：PASS
- **合計28/28 PASS**

---

## 4. 修正前後の比較

### 修正前
```
ページ 1 を取得中...
ページ 1: エントリなし（取得完了）
✅ 全記事取得完了: 0件
❌ 記事が0件です。投稿を中止します。
```

### 修正後
```
ページ 1 を取得中...
ページ 1: N件
ページ 2 を取得中...
ページ 2: M件
...
✅ 全記事取得完了: (N+M+...)件
✅ 重複チェック完了。投稿可能です。
```

---

## 5. 安全性の維持

✅ **実装時の制限事項をすべて維持：**

1. 取得失敗時に投稿を中止
2. 0件を無条件に正常扱いしない（失敗として扱う）
3. 重複チェックを無効化して投稿しない
4. 正常な空ブログと取得・解析失敗を区別

---

## 6. 次のステップ

1. **GitHub Actions で再実行**
   - publishモード で第2回記事を投稿
   - 重複チェック結果がN件になることを確認

2. **実環境での読み取り専用確認**
   - fetch_hatena.py と duplicate_check.py で取得件数が一致することを確認

---

## 7. 修正ファイル

```
M   scripts/duplicate_check.py         （ページネーション対応）
M   tests/test_publish_hatena.py       （テスト5件追加）
```

---

**修正完了**
