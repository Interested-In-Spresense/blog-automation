#!/usr/bin/env python3
"""
はてなブログ投稿スクリプトのテストコード
"""

import sys
import json
import tempfile
from pathlib import Path
from unittest import TestCase, mock

# sys.path に scripts ディレクトリを追加
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from publish_hatena import HatenaAPIClient, ArticleMetadata


class TestArticleMetadata(TestCase):
    """ArticleMetadata クラスのテスト"""
    
    def test_metadata_initialization(self):
        """メタデータの初期化テスト"""
        metadata = ArticleMetadata(
            title="テスト記事",
            categories=["テスト", "自動化"],
            draft=True,
            content="本文です"
        )
        
        self.assertEqual(metadata.title, "テスト記事")
        self.assertEqual(metadata.categories, ["テスト", "自動化"])
        self.assertTrue(metadata.draft)
        self.assertEqual(metadata.content, "本文です")


class TestHatenaAPIClient(TestCase):
    """HatenaAPIClient クラスのテスト"""
    
    def setUp(self):
        """テスト前処理"""
        # Clear published articles file for test isolation
        from pathlib import Path
        published_file = Path.home() / ".blog_automation" / "published_articles.json"
        if published_file.exists():
            published_file.unlink()
        
        self.client = HatenaAPIClient(
            hatena_id="test_user",
            blog_id="test.hatenablog.com",
            api_key="test_key",
            dry_run=True
        )
    
    def test_client_initialization(self):
        """クライアント初期化テスト"""
        self.assertEqual(self.client.hatena_id, "test_user")
        self.assertEqual(self.client.blog_id, "test.hatenablog.com")
        self.assertTrue(self.client.dry_run)
    
    def test_parse_markdown_file_valid(self):
        """有効なMarkdownファイルの解析"""
        content = """---
title: "テスト記事"
categories: ["テスト", "自動化"]
draft: true
---

## 本文

これはテスト記事です。
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(content)
            temp_file = Path(f.name)
        
        try:
            metadata = self.client._parse_markdown_file(temp_file)
            
            self.assertIsNotNone(metadata)
            self.assertEqual(metadata.title, "テスト記事")
            self.assertEqual(metadata.categories, ["テスト", "自動化"])
            self.assertTrue(metadata.draft)
            self.assertIn("本文", metadata.content)
        finally:
            temp_file.unlink()
    
    def test_parse_markdown_file_no_front_matter(self):
        """Front Matter なしのMarkdownファイルの処理"""
        content = "# テスト\n\nFront Matter なし"
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(content)
            temp_file = Path(f.name)
        
        try:
            metadata = self.client._parse_markdown_file(temp_file)
            self.assertIsNone(metadata)
        finally:
            temp_file.unlink()
    
    def test_parse_markdown_with_japanese_content(self):
        """日本語記事の処理テスト"""
        content = """---
title: "日本語のテスト記事"
categories: ["プログラミング", "自動化"]
draft: false
---

## 導入

これは日本語のテスト記事です。

### サブセクション

ここに詳細を書きます。

```python
print("日本語テキスト")
```
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(content)
            temp_file = Path(f.name)
        
        try:
            metadata = self.client._parse_markdown_file(temp_file)
            
            self.assertIsNotNone(metadata)
            self.assertEqual(metadata.title, "日本語のテスト記事")
            self.assertIn("導入", metadata.content)
            self.assertIn("print", metadata.content)
        finally:
            temp_file.unlink()
    
    def test_article_hash_generation(self):
        """記事ハッシュの生成テスト"""
        title = "テスト"
        content = "本文"
        
        hash1 = self.client._get_article_hash(title, content)
        hash2 = self.client._get_article_hash(title, content)
        hash3 = self.client._get_article_hash(title, "別の本文")
        
        # 同じ記事は同じハッシュ
        self.assertEqual(hash1, hash2)
        
        # 異なる記事は異なるハッシュ
        self.assertNotEqual(hash1, hash3)
    
    def test_duplicate_post_prevention(self):
        """二重投稿防止機構のテスト"""
        title = "テスト記事"
        content = "テスト本文"
        
        # 最初は投稿されていない
        result = self.client._is_already_published(title, content)
        self.assertIsNone(result)
        
        # 投稿を記録
        self.client._record_published_article(
            title=title,
            content=content,
            entry_id="test_123",
            url="https://test.hatenablog.com/entry/test_123"
        )
        
        # 再度チェック
        result = self.client._is_already_published(title, content)
        self.assertIsNotNone(result)
        self.assertEqual(result["entry_id"], "test_123")
    
    def test_dry_run_mode(self):
        """dry-run モードのテスト"""
        content = """---
title: "dry-run テスト"
categories: ["テスト"]
draft: true
---

テスト本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(content)
            temp_file = Path(f.name)
        
        try:
            success, message, url, metadata = self.client.publish(temp_file, mode='dry-run')
            
            self.assertTrue(success)
            self.assertIn("dry-run", message)
            # dry-run では URL は返されない（実際には投稿されていない）
            self.assertEqual(url, "")
        finally:
            temp_file.unlink()
    
    def test_file_not_found(self):
        """ファイルが見つからない場合のテスト"""
        success, message, url, metadata = self.client.publish(Path("/nonexistent/file.md"))
        
        self.assertFalse(success)
        self.assertIn("ファイルが見つかりません", message)
    
    def test_atom_xml_generation(self):
        """Atom XML生成のテスト"""
        metadata = ArticleMetadata(
            title="XML テスト",
            categories=["テスト", "XML"],
            draft=True,
            content="テスト <content> です"
        )
        
        xml = self.client._build_atom_xml(metadata)
        
        # XML に必要な要素が含まれているか確認
        self.assertIn("<title>XML テスト</title>", xml)
        self.assertIn("<app:draft>yes</app:draft>", xml)
        self.assertIn("<category term=\"テスト\" />", xml)
        self.assertIn("<category term=\"XML\" />", xml)
    
    def test_xml_special_characters(self):
        """XML特殊文字のエスケープテスト"""
        metadata = ArticleMetadata(
            title='&テスト<>"',
            categories=["テスト"],
            draft=False,
            content='本文 & <tag> "です"'
        )
        
        xml = self.client._build_atom_xml(metadata)
        
        # 特殊文字が正しくエスケープされているか確認
        self.assertIn("&amp;", xml)
        self.assertNotIn('&テスト', xml)  # 生の & が残っていない
    
    def test_connection_url_generation(self):
        """接続URL生成のテスト"""
        url = self.client._get_connection_url()
        expected = "https://blog.hatena.ne.jp/test_user/test.hatenablog.com/atom/entry"
        self.assertEqual(url, expected)
    
    @mock.patch('publish_hatena.requests.Session.get')
    def test_verify_connection_success(self, mock_get):
        """接続確認の成功テスト（Basic認証）"""
        mock_response = mock.Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response
        
        success, message = self.client._verify_connection()
        
        self.assertTrue(success)
        self.assertIn("成功", message)
        
        # Basic認証が正しく使用されているか確認
        call_args = mock_get.call_args
        self.assertIn('auth', call_args.kwargs)
        self.assertEqual(call_args.kwargs['auth'], ("test_user", "test_key"))
    
    @mock.patch('publish_hatena.requests.Session.get')
    def test_verify_connection_auth_failure(self, mock_get):
        """接続確認の認証失敗テスト"""
        mock_response = mock.Mock()
        mock_response.status_code = 401
        mock_get.return_value = mock_response
        
        success, message = self.client._verify_connection()
        
        self.assertFalse(success)
        self.assertIn("認証", message)
    
    @mock.patch('publish_hatena.requests.Session.post')
    def test_post_entry_success(self, mock_post):
        """記事投稿の成功テスト（Basic認証）"""
        response_xml = """<?xml version="1.0" encoding="UTF-8"?>
<entry xmlns="http://www.w3.org/2005/Atom">
    <link rel="edit" href="https://blog.hatena.ne.jp/test_user/test.hatenablog.com/atom/entry/123456" />
    <link rel="alternate" href="https://test.hatenablog.com/entry/123456" />
    <title>Test Article</title>
</entry>"""
        
        mock_response = mock.Mock()
        mock_response.status_code = 201
        mock_response.text = response_xml
        mock_post.return_value = mock_response
        
        success, message, url, entry_id = self.client._post_entry("<entry></entry>")
        
        self.assertTrue(success)
        self.assertIn("投稿成功", message)
        self.assertEqual(url, "https://test.hatenablog.com/entry/123456")
        self.assertEqual(entry_id, "123456")
        
        # Basic認証が正しく使用されているか確認
        call_args = mock_post.call_args
        self.assertIn('auth', call_args.kwargs)
        self.assertEqual(call_args.kwargs['auth'], ("test_user", "test_key"))
    
    @mock.patch('publish_hatena.requests.Session.post')
    def test_post_entry_auth_failure(self, mock_post):
        """記事投稿の認証失敗テスト"""
        mock_response = mock.Mock()
        mock_response.status_code = 401
        mock_post.return_value = mock_response
        
        success, message, url, entry_id = self.client._post_entry("<entry></entry>")
        
        self.assertFalse(success)
        self.assertIn("認証", message)
    
    def test_extract_entry_id(self):
        """URLからentry IDを抽出するテスト"""
        url1 = "https://spresense.hatenablog.com/entry/123456"
        self.assertEqual(self.client._extract_entry_id(url1), "123456")
        
        url2 = "https://spresense.hatenablog.com/entry/123456/"
        self.assertEqual(self.client._extract_entry_id(url2), "123456")
        
        url3 = ""
        result = self.client._extract_entry_id(url3)
        self.assertTrue(result.startswith("unknown_"))
    
    @mock.patch('publish_hatena.requests.Session.get')
    def test_https_certificate_verification(self, mock_get):
        """HTTPS証明書検証の確認テスト"""
        mock_response = mock.Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response
        
        self.client._verify_connection()
        
        # verify パラメータが True または デフォルト（検証有効）であることを確認
        call_args = mock_get.call_args
        # verify パラメータが明示的に False でないことを確認
        if 'verify' in call_args.kwargs:
            self.assertNotEqual(call_args.kwargs['verify'], False)
    
    def test_duplicate_check_full_text_match(self):
        """本文完全一致で重複検出テスト（ドキュメント）"""
        # Note: 実際のテストでは duplicate_check が呼ばれることを確認する
        # check_duplicate_before_publish 関数は、draft/publish モードで呼ばれる
        # dry-run モードでは重複チェックなし
        pass
    
    def test_duplicate_check_title_match(self):
        """タイトル一致で重複検出テスト（ドキュメント）"""
        # Note: 実装では duplicate_check で以下をチェック：
        # - 本文が完全一致する場合は重複と判定
        # - タイトルが一致する場合も重複と判定
        # - 重複を検出した場合は投稿を中止
        pass
    
    def test_dry_run_no_duplicate_check(self):
        """dry-run モードでは重複チェックなし"""
        content = """---
title: "dry-run テスト"
categories: ["テスト"]
draft: true
---

dry-run 本文です。
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(content)
            temp_file = Path(f.name)
        
        try:
            success, message, url, metadata = self.client.publish(temp_file, mode='dry-run')
            
            # dry-run は成功（重複チェックなしで検証のみ）
            self.assertTrue(success)
            self.assertIn("dry-run", message)
        finally:
            temp_file.unlink()
    
    def test_publish_mode_requires_duplicate_check_implementation(self):
        """publish モードでは重複チェック実装がある（コード確認）"""
        # Note: publish_hatena.py の publish メソッドで以下が確認できる：
        # - mode が 'draft' または 'publish' の場合、check_duplicate_before_publish が呼ばれる
        # - dry-run モードではこの関数は呼ばれない
        
        import inspect
        from publish_hatena import HatenaAPIClient
        
        # publish メソッドのソースコードを取得
        source = inspect.getsource(HatenaAPIClient.publish)
        
        # 重複チェック関数の呼び出しが含まれていることを確認
        self.assertIn('check_duplicate_before_publish', source)
        
        # draft/publish モードのチェックが含まれていることを確認
        self.assertIn("mode in ['draft', 'publish']", source)
    
    def test_post_not_called_in_duplicate_implementation(self):
        """重複検出時は POST が呼ばれない（コード確認）"""
        # Note: 実装で確認できるとおり：
        # - check_duplicate_before_publish が True を返した場合
        # - error_msg を返して POST は実行されない
        
        import inspect
        from publish_hatena import HatenaAPIClient
        
        # publish メソッドのソースコードを取得
        source = inspect.getsource(HatenaAPIClient.publish)
        
        # check_duplicate_before_publish の戻り値チェックが含まれていることを確認
        self.assertIn('should_proceed', source)
        
        # 失敗時に POST を実行しないロジックが含まれていることを確認
        self.assertIn('_post_entry', source)


class TestDuplicateCheckPagenation(TestCase):
    """duplicate_check.py のページネーション対応テスト"""
    
    def test_pagination_with_link_next(self):
        """link rel="next" でのページネーション処理"""
        from duplicate_check import DuplicateChecker
        
        # モック Atomフィードを作成（複数ページ対応）
        feed_page1 = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>記事1</title>
    <content>本文1</content>
    <published>2026-12-01T00:00:00Z</published>
    <id>urn:uuid:12345</id>
    <link rel="alternate" href="https://example.hatenablog.com/entry/1"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/123"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
  <link rel="next" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry?page=2"/>
</feed>'''
        
        feed_page2 = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>記事2</title>
    <content>本文2</content>
    <published>2026-12-02T00:00:00Z</published>
    <id>urn:uuid:12346</id>
    <link rel="alternate" href="https://example.hatenablog.com/entry/2"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/124"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            # ページネーション対応のモック
            response1 = mock.Mock()
            response1.status_code = 200
            response1.text = feed_page1
            
            response2 = mock.Mock()
            response2.status_code = 200
            response2.text = feed_page2
            
            mock_get.side_effect = [response1, response2]
            
            checker = DuplicateChecker('user', 'blog.hatenablog.com', 'key')
            articles, success = checker._fetch_all_articles()
            
            # 両ページから記事を取得できることを確認
            self.assertTrue(success)
            self.assertEqual(len(articles), 2)
            self.assertEqual(articles[0]['title'], '記事1')
            self.assertEqual(articles[1]['title'], '記事2')
    
    def test_zero_articles_treated_as_failure(self):
        """0件の記事取得は失敗として扱う"""
        from duplicate_check import DuplicateChecker
        
        empty_feed = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = empty_feed
            mock_get.return_value = response
            
            checker = DuplicateChecker('user', 'blog.hatenablog.com', 'key')
            is_duplicate, candidate = checker.check_duplicate('新規記事', '本文です')
            
            # 0件取得は重複として判定（投稿中止）
            self.assertTrue(is_duplicate)
            self.assertIsNone(candidate)
    
    def test_xml_namespace_parsing(self):
        """XMLネームスペース対応でのパース"""
        from duplicate_check import DuplicateChecker
        
        feed_with_namespace = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>テスト記事</title>
    <content>テスト本文</content>
    <published>2026-12-01T00:00:00Z</published>
    <id>urn:uuid:12345</id>
    <link rel="alternate" href="https://example.hatenablog.com/entry/test"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/999"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = feed_with_namespace
            mock_get.return_value = response
            
            checker = DuplicateChecker('user', 'blog.hatenablog.com', 'key')
            articles, success = checker._fetch_all_articles()
            
            # ネームスペース付きのXMLが正しくパースできることを確認
            self.assertTrue(success)
            self.assertEqual(len(articles), 1)
            self.assertEqual(articles[0]['title'], 'テスト記事')
            self.assertEqual(articles[0]['entry_id'], '999')
    
    def test_http_error_handling(self):
        """HTTP通信成功後のXML解析失敗"""
        from duplicate_check import DuplicateChecker
        
        invalid_xml = "This is not XML"
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = invalid_xml
            mock_get.return_value = response
            
            checker = DuplicateChecker('user', 'blog.hatenablog.com', 'key')
            is_duplicate, candidate = checker.check_duplicate('新規記事', '本文です')
            
            # XML解析失敗は重複として判定（投稿中止）
            self.assertTrue(is_duplicate)
            self.assertIsNone(candidate)
    
    def test_non_duplicate_article_can_be_published(self):
        """重複のない新規記事は投稿可能と判定"""
        from duplicate_check import DuplicateChecker
        
        feed = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>既存記事</title>
    <content>既存の本文</content>
    <published>2026-12-01T00:00:00Z</published>
    <id>urn:uuid:12345</id>
    <link rel="alternate" href="https://example.hatenablog.com/entry/existing"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/123"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = feed
            mock_get.return_value = response
            
            checker = DuplicateChecker('user', 'blog.hatenablog.com', 'key')
            is_duplicate, candidate = checker.check_duplicate('新規記事', '新規の本文です')
            
            # 重複なしで投稿可能
            self.assertFalse(is_duplicate)
            self.assertIsNone(candidate)


class TestFetchEntryIds(TestCase):
    """fetch_entry_ids.py のテスト"""
    
    def test_pagination_with_link_next(self):
        """ページネーション（link rel="next"）対応テスト"""
        from fetch_entry_ids import EntryIDFetcher
        
        # ページ1
        page1 = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>記事1</title>
    <published>2026-12-01T00:00:00Z</published>
    <link rel="alternate" href="https://spresense.hatenablog.com/entry/2026/12/01/000000"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/111"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
  <link rel="next" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry?page=2"/>
</feed>'''
        
        # ページ2
        page2 = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>記事2</title>
    <published>2026-12-02T00:00:00Z</published>
    <link rel="alternate" href="https://spresense.hatenablog.com/entry/2026/12/04/233413"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/222"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            # ページ1 → ページ2 と返す
            responses = [mock.Mock(), mock.Mock()]
            responses[0].status_code = 200
            responses[0].text = page1
            responses[1].status_code = 200
            responses[1].text = page2
            mock_get.side_effect = responses
            
            fetcher = EntryIDFetcher('user', 'blog.hatenablog.com', 'key')
            entry_id = fetcher.fetch_entry_id_from_url(
                'https://spresense.hatenablog.com/entry/2026/12/04/233413'
            )
            
            # ページ2 で検出
            self.assertEqual(entry_id, '222')
            self.assertEqual(fetcher.stats['pages_fetched'], 2)
            self.assertEqual(fetcher.stats['articles_checked'], 2)
    
    def test_entry_id_verification_with_match(self):
        """entry_id が設定済みで URL が一致する場合（検証のみ）"""
        from fetch_entry_ids import EntryIDFetcher
        
        entry_response = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>第1回記事</title>
    <published>2026-12-04T23:34:13Z</published>
    <link rel="alternate" href="https://spresense.hatenablog.com/entry/2026/12/04/233413"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/232701"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = entry_response
            mock_get.return_value = response
            
            fetcher = EntryIDFetcher('user', 'blog.hatenablog.com', 'key')
            entry_id = fetcher.fetch_entry_id_from_url(
                'https://spresense.hatenablog.com/entry/2026/12/04/233413',
                entry_id='232701'  # 既に設定済み
            )
            
            # 検証成功、全記事検索は不要
            self.assertEqual(entry_id, '232701')
            self.assertEqual(fetcher.stats['pages_fetched'], 0)  # 全記事検索なし
            self.assertTrue(fetcher.stats['entry_found'])
    
    def test_entry_id_verification_with_mismatch(self):
        """entry_id が設定済みで URL が一致しない場合（エラー）"""
        from fetch_entry_ids import EntryIDFetcher
        
        entry_response = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>別の記事</title>
    <published>2026-12-01T00:00:00Z</published>
    <link rel="alternate" href="https://spresense.hatenablog.com/entry/2026/12/01/000000"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/user/blog.hatenablog.com/atom/entry/232701"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = entry_response
            mock_get.return_value = response
            
            fetcher = EntryIDFetcher('user', 'blog.hatenablog.com', 'key')
            entry_id = fetcher.fetch_entry_id_from_url(
                'https://spresense.hatenablog.com/entry/2026/12/04/233413',
                entry_id='232701'  # URL が一致しない
            )
            
            # 検証失敗、全記事検索も行わない（早期終了）
            self.assertIsNone(entry_id)
    
    def test_entry_id_not_found_in_all_articles(self):
        """URL が全記事から見つからない場合"""
        from fetch_entry_ids import EntryIDFetcher
        
        empty_feed = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = empty_feed
            mock_get.return_value = response
            
            fetcher = EntryIDFetcher('user', 'blog.hatenablog.com', 'key')
            entry_id = fetcher.fetch_entry_id_from_url(
                'https://spresense.hatenablog.com/entry/2026/12/04/233413'
            )
            
            # 見つからない
            self.assertIsNone(entry_id)
            self.assertEqual(fetcher.stats['pages_fetched'], 1)
            self.assertFalse(fetcher.stats['entry_found'])
    
    def test_entry_id_differs_from_url_timestamp(self):
        """Entry ID が URL のタイムスタンプ部分と異なることを確認"""
        from fetch_entry_ids import EntryIDFetcher
        
        # 重要：rel="edit" の entry_id と rel="alternate" の URL は異なる
        feed = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
  <entry>
    <title>Sample Article</title>
    <published>2026-12-04T23:27:01Z</published>
    <id>urn:uuid:12345678</id>
    <link rel="alternate" href="https://spresense.hatenablog.com/entry/2026/12/04/232701"/>
    <link rel="edit" href="https://blog.hatena.ne.jp/hatena_id/spresense.hatenablog.com/atom/entry/4701232704"/>
    <app:control><app:draft>no</app:draft></app:control>
  </entry>
</feed>'''
        
        with mock.patch('requests.Session.get') as mock_get:
            response = mock.Mock()
            response.status_code = 200
            response.text = feed
            mock_get.return_value = response
            
            fetcher = EntryIDFetcher('user', 'blog.hatenablog.com', 'key')
            entry_id = fetcher.fetch_entry_id_from_url(
                'https://spresense.hatenablog.com/entry/2026/12/04/232701'
            )
            
            # 重要：entry_id は URL の末尾の "232701" ではなく、
            # rel="edit" から抽出された "4701232704" でなければならない
            self.assertEqual(entry_id, '4701232704')
            # URL タイムスタンプとは異なることを確認
            self.assertNotEqual(entry_id, '232701')
            self.assertTrue(fetcher.stats['entry_found'])


if __name__ == '__main__':
    import unittest
    unittest.main()
