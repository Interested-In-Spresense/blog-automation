#!/usr/bin/env python3
"""
fetch_hatena.py のユニットテスト
"""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
import json
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from fetch_hatena import HatenaFetcher
from publish_hatena import HatenaAPIClient


class TestHatenaFetcher:
    """HatenaFetcher のテストクラス"""

    @pytest.fixture
    def fetcher(self):
        """テスト用の Fetcher インスタンスを作成"""
        return HatenaFetcher(blog_id='testblog', api_key='testkey')

    # --- Atom フィード パース テスト ---

    def test_parse_atom_feed_simple(self, fetcher):
        """シンプルな Atom フィードのパース"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:12345</id>
        <title>Test Article</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://testblog.hatenablog.com/entry/40371224"/>
        <category term="TestCategory"/>
        <app:control>
            <app:draft>no</app:draft>
        </app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 1
        assert articles[0]['article_id'] == 'urn:uuid:12345'
        assert articles[0]['title'] == 'Test Article'
        assert articles[0]['is_draft'] is False
        assert articles[0]['categories'] == ['TestCategory']
        assert next_url is None

    def test_parse_atom_feed_multiple_entries(self, fetcher):
        """複数の entry を持つ Atom フィード"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:1</id>
        <title>Article 1</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
    <entry>
        <id>urn:uuid:2</id>
        <title>Article 2</title>
        <published>2026-05-08T10:30:00+09:00</published>
        <updated>2026-05-08T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/2"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 2
        assert articles[0]['article_id'] == 'urn:uuid:1'
        assert articles[1]['article_id'] == 'urn:uuid:2'

    def test_parse_atom_feed_draft_detection(self, fetcher):
        """下書き記事の判定"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:published</id>
        <title>Published</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/pub"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
    <entry>
        <id>urn:uuid:draft</id>
        <title>Draft</title>
        <published>2026-05-08T10:30:00+09:00</published>
        <updated>2026-05-08T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/draft"/>
        <app:control><app:draft>yes</app:draft></app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 2
        assert articles[0]['is_draft'] is False
        assert articles[1]['is_draft'] is True

    def test_parse_atom_feed_pagination_link(self, fetcher):
        """ページネーションリンクの抽出"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <link rel="next" href="https://blog.hatena.ne.jp/user/blog/atom/entry?page=2"/>
    <entry>
        <id>urn:uuid:1</id>
        <title>Article</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 1
        assert next_url == 'https://blog.hatena.ne.jp/user/blog/atom/entry?page=2'

    def test_parse_atom_feed_multiple_categories(self, fetcher):
        """複数のカテゴリーを持つ記事"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:1</id>
        <title>Article</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <category term="Cat1"/>
        <category term="Cat2"/>
        <category term="Cat3"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 1
        assert articles[0]['categories'] == ['Cat1', 'Cat2', 'Cat3']

    def test_parse_atom_feed_missing_link(self, fetcher):
        """link rel="alternate" がない場合"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:1</id>
        <title>Article</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 1
        assert articles[0]['url'] == ''

    def test_parse_atom_feed_invalid_xml(self, fetcher):
        """不正な XML は適切にハンドル"""
        atom_content = "Invalid XML"
        
        articles, next_url = fetcher.parse_atom_feed(atom_content)
        
        assert len(articles) == 0
        assert next_url is None
        assert len(fetcher.stats['errors']) > 0

    # --- 記事追加 テスト ---

    def test_add_article_success(self, fetcher):
        """記事の追加が成功"""
        article = {
            'article_id': 'urn:uuid:1',
            'url': 'https://test.hatenablog.com/entry/1',
            'title': 'Test',
            'published_at': '2026-05-07T10:30:00+09:00',
            'updated_at': '2026-05-07T10:30:00+09:00',
            'is_draft': False,
            'categories': [],
        }
        
        result = fetcher.add_article(article)
        
        assert result is True
        assert len(fetcher.articles) == 1
        assert fetcher.stats['total_fetched'] == 1
        assert fetcher.stats['published_articles'] == 1

    def test_add_article_draft(self, fetcher):
        """下書き記事の追加"""
        article = {
            'article_id': 'urn:uuid:draft',
            'url': 'https://test.hatenablog.com/entry/draft',
            'title': 'Draft Article',
            'published_at': '2026-05-07T10:30:00+09:00',
            'updated_at': '2026-05-07T10:30:00+09:00',
            'is_draft': True,
            'categories': [],
        }
        
        result = fetcher.add_article(article)
        
        assert result is True
        assert fetcher.stats['draft_articles'] == 1
        assert fetcher.stats['published_articles'] == 0

    def test_add_article_duplicate(self, fetcher):
        """重複する URL は無視"""
        article = {
            'article_id': 'urn:uuid:1',
            'url': 'https://test.hatenablog.com/entry/1',
            'title': 'Test',
            'published_at': '2026-05-07T10:30:00+09:00',
            'updated_at': '2026-05-07T10:30:00+09:00',
            'is_draft': False,
            'categories': [],
        }
        
        fetcher.add_article(article)
        result = fetcher.add_article(article)
        
        assert result is False
        assert len(fetcher.articles) == 1

    # --- API URL 構築 テスト ---

    def test_build_api_url(self, fetcher):
        """API URL の構築"""
        url = fetcher._build_api_url()
        
        assert 'blog.hatena.ne.jp' in url
        assert 'testblog' in url
        assert 'atom/entry' in url
    
    def test_build_api_url_with_hatena_id(self):
        """hatena_id を指定した API URL の構築（blog_id がドメイン名を含む場合）"""
        fetcher = HatenaFetcher(hatena_id='spresense', blog_id='spresense.hatenablog.com', api_key='testkey')
        url = fetcher._build_api_url()
        
        # Format: https://blog.hatena.ne.jp/{hatena_id}/{blog_id}/atom/entry
        # Note: blog_id already includes domain, so no .hatenablog.com suffix
        assert url == 'https://blog.hatena.ne.jp/spresense/spresense.hatenablog.com/atom/entry'
    
    def test_basic_auth_header(self):
        """Basic 認証ヘッダの生成"""
        import base64
        fetcher = HatenaFetcher(hatena_id='tomonobu', blog_id='spresense', api_key='testkey')
        
        # Authorization ヘッダを確認
        auth_header = fetcher.session.headers.get('Authorization', '')
        assert auth_header.startswith('Basic ')
        
        # デコードして hatena_id:api_key の形式を確認
        encoded = auth_header.replace('Basic ', '')
        decoded = base64.b64decode(encoded).decode('ascii')
        assert decoded == 'tomonobu:testkey'

    # --- Fetch with retry テスト ---

    @patch('fetch_hatena.requests.Session.get')
    def test_fetch_with_retry_success(self, mock_get, fetcher):
        """正常な Fetch"""
        mock_response = Mock()
        mock_response.text = '<feed>Success</feed>'
        mock_response.status_code = 200
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        result = fetcher.fetch_with_retry('https://example.com/test')
        
        assert result == '<feed>Success</feed>'
        assert mock_get.call_count == 1

    @patch('fetch_hatena.requests.Session.get')
    def test_fetch_with_retry_401_auth_error(self, mock_get, fetcher):
        """認証エラー（401）の処理"""
        mock_response = Mock()
        mock_response.status_code = 401
        mock_get.return_value = mock_response
        
        result = fetcher.fetch_with_retry('https://example.com/test')
        
        assert result is None
        assert fetcher.stats['auth_failed'] is True
        assert len(fetcher.stats['errors']) == 1
        assert 'Authentication failed' in fetcher.stats['errors'][0]

    @patch('fetch_hatena.requests.Session.get')
    @patch('fetch_hatena.time.sleep')
    def test_fetch_with_retry_max_retries(self, mock_sleep, mock_get, fetcher):
        """最大リトライを超える"""
        import requests
        mock_get.side_effect = requests.RequestException("Network error")
        
        result = fetcher.fetch_with_retry('https://example.com/test', max_retries=2)
        
        assert result is None
        assert mock_get.call_count == 2
        assert len(fetcher.stats['errors']) == 1


class TestHatenaURLConsistency:
    """投稿スクリプトとの API URL 一致テスト"""

    def test_fetch_and_publish_api_url_match(self):
        """fetch_hatena と publish_hatena で同じ API URL が生成されることを確認"""
        # 実際の Secrets 値を模擬
        hatena_id = 'spresense'
        blog_id = 'spresense.hatenablog.com'
        api_key = 'testkey'
        
        # Fetcher のエンドポイント
        fetcher = HatenaFetcher(hatena_id=hatena_id, blog_id=blog_id, api_key=api_key)
        fetch_url = fetcher._build_api_url()
        
        # Publisher のエンドポイント
        publisher = HatenaAPIClient(hatena_id=hatena_id, blog_id=blog_id, api_key=api_key)
        publish_url = publisher._get_connection_url()
        
        # 両方が同じ URL を生成することを確認
        assert fetch_url == publish_url, \
            f"URL mismatch: fetch={fetch_url}, publish={publish_url}"
        
        # 正しいフォーマットを確認
        expected_url = f'https://blog.hatena.ne.jp/{hatena_id}/{blog_id}/atom/entry'
        assert fetch_url == expected_url
        assert publish_url == expected_url


class TestHatenaFetcherIntegration:
    """統合テスト（モック使用）"""

    @pytest.fixture
    def fetcher(self):
        return HatenaFetcher(blog_id='testblog', api_key='testkey')

    @patch('fetch_hatena.HatenaFetcher.fetch_with_retry')
    def test_fetch_all_simple(self, mock_fetch, fetcher):
        """シンプルな全取得（1ページ）"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:1</id>
        <title>Article 1</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        mock_fetch.return_value = atom_content
        
        success = fetcher.fetch_all()
        
        assert success is True
        assert len(fetcher.articles) == 1
        assert fetcher.stats['pages_processed'] == 1

    @patch('fetch_hatena.HatenaFetcher.fetch_with_retry')
    def test_fetch_all_pagination(self, mock_fetch, fetcher):
        """ページネーション処理のテスト"""
        # ページ 1
        page1_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <link rel="next" href="https://blog.hatena.ne.jp/testblog/testblog.hatenablog.com/atom/entry?page=2"/>
    <entry>
        <id>urn:uuid:1</id>
        <title>Article 1</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        # ページ 2
        page2_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:2</id>
        <title>Article 2</title>
        <published>2026-05-08T10:30:00+09:00</published>
        <updated>2026-05-08T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/2"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        mock_fetch.side_effect = [page1_content, page2_content]
        
        success = fetcher.fetch_all()
        
        assert success is True
        assert len(fetcher.articles) == 2
        assert fetcher.stats['pages_processed'] == 2

    @patch('fetch_hatena.HatenaFetcher.fetch_with_retry')
    def test_fetch_all_infinite_loop_detection(self, mock_fetch, fetcher):
        """無限ループの検出"""
        # 同じページを返す
        loop_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <link rel="next" href="https://blog.hatena.ne.jp/testblog/testblog.hatenablog.com/atom/entry?page=1"/>
    <entry>
        <id>urn:uuid:1</id>
        <title>Article</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        def side_effect_func(url):
            # 2回目以降は同じ URL を返す
            return loop_content

        mock_fetch.side_effect = side_effect_func
        
        success = fetcher.fetch_all()
        
        # 無限ループが検出される
        assert len(fetcher.stats['seen_pages']) >= 2

    @patch('fetch_hatena.HatenaFetcher.fetch_with_retry')
    def test_fetch_all_mixed_draft_published(self, mock_fetch, fetcher):
        """下書きと公開記事の混在"""
        atom_content = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:app="http://www.w3.org/2007/app">
    <entry>
        <id>urn:uuid:pub1</id>
        <title>Published 1</title>
        <published>2026-05-07T10:30:00+09:00</published>
        <updated>2026-05-07T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/pub1"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
    <entry>
        <id>urn:uuid:draft1</id>
        <title>Draft 1</title>
        <published>2026-05-08T10:30:00+09:00</published>
        <updated>2026-05-08T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/draft1"/>
        <app:control><app:draft>yes</app:draft></app:control>
    </entry>
    <entry>
        <id>urn:uuid:pub2</id>
        <title>Published 2</title>
        <published>2026-05-09T10:30:00+09:00</published>
        <updated>2026-05-09T10:30:00+09:00</updated>
        <link rel="alternate" href="https://test.hatenablog.com/entry/pub2"/>
        <app:control><app:draft>no</app:draft></app:control>
    </entry>
</feed>'''

        mock_fetch.return_value = atom_content
        
        success = fetcher.fetch_all()
        
        assert success is True
        assert fetcher.stats['published_articles'] == 2
        assert fetcher.stats['draft_articles'] == 1
        assert len(fetcher.articles) == 3

    def test_save_to_json(self, fetcher, tmp_path):
        """JSON 保存のテスト"""
        article = {
            'article_id': 'urn:uuid:1',
            'url': 'https://test.hatenablog.com/entry/1',
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00',
            'updated_at': '2026-05-07T10:30:00+09:00',
            'is_draft': False,
            'categories': ['Test'],
        }
        fetcher.add_article(article)
        
        output_file = tmp_path / "test-output.json"
        fetcher.save_to_json(output_file)
        
        assert output_file.exists()
        
        with open(output_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        assert 'metadata' in data
        assert 'articles' in data
        assert len(data['articles']) == 1
        assert data['articles'][0]['article_id'] == 'urn:uuid:1'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
