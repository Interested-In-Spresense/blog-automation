#!/usr/bin/env python3
"""
fetch_livedoor.py のユニットテスト
"""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
import json
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from fetch_livedoor import LivedoorFetcher


class TestLivedoorFetcher:
    """LivedoorFetcher のテストクラス"""

    @pytest.fixture
    def fetcher(self):
        """テスト用の Fetcher インスタンスを作成"""
        return LivedoorFetcher()

    # --- RSS パース テスト ---

    def test_parse_rss_simple(self, fetcher):
        """RSS フィードのシンプルな解析テスト"""
        rss_content = '''<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rss="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
    <rss:item>
        <rss:title>Test Article</rss:title>
        <rss:link>https://spresense.livedoor.blog/archives/40371224.html</rss:link>
        <dc:date>2026-05-07T10:30:00+09:00</dc:date>
        <rss:description>Category: Test</rss:description>
    </rss:item>
</rdf:RDF>'''

        articles = fetcher.parse_rss(rss_content)
        
        assert len(articles) == 1
        assert articles[0]['article_id'] == '40371224'
        assert articles[0]['url'] == 'https://spresense.livedoor.blog/archives/40371224.html'
        assert articles[0]['title'] == 'Test Article'
        assert articles[0]['published_at'] == '2026-05-07T10:30:00+09:00'
        assert articles[0]['source'] == 'rss'

    def test_parse_rss_multiple_items(self, fetcher):
        """RSS フィードに複数の item がある場合"""
        rss_content = '''<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rss="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
    <rss:item>
        <rss:title>Article 1</rss:title>
        <rss:link>https://spresense.livedoor.blog/archives/40371224.html</rss:link>
        <dc:date>2026-05-07T10:30:00+09:00</dc:date>
    </rss:item>
    <rss:item>
        <rss:title>Article 2</rss:title>
        <rss:link>https://spresense.livedoor.blog/archives/40371225.html</rss:link>
        <dc:date>2026-05-08T10:30:00+09:00</dc:date>
    </rss:item>
</rdf:RDF>'''

        articles = fetcher.parse_rss(rss_content)
        
        assert len(articles) == 2
        assert articles[0]['article_id'] == '40371224'
        assert articles[1]['article_id'] == '40371225'

    def test_parse_rss_missing_link(self, fetcher):
        """link 要素が無い item は無視"""
        rss_content = '''<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rss="http://purl.org/rss/1.0/">
    <rss:item>
        <rss:title>Article without link</rss:title>
    </rss:item>
</rdf:RDF>'''

        articles = fetcher.parse_rss(rss_content)
        
        assert len(articles) == 0

    def test_parse_rss_invalid_xml(self, fetcher):
        """不正な XML は適切にハンドル"""
        rss_content = "Invalid XML content"
        
        articles = fetcher.parse_rss(rss_content)
        
        assert len(articles) == 0
        assert len(fetcher.stats['errors']) > 0

    # --- サイトマップ パース テスト ---

    def test_parse_sitemap_index(self, fetcher):
        """サイトマップインデックスのパース"""
        sitemap_index_content = '''<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <sitemap>
        <loc>https://spresense.livedoor.blog/sitemap-2024-01.xml</loc>
    </sitemap>
    <sitemap>
        <loc>https://spresense.livedoor.blog/sitemap-2024-02.xml</loc>
    </sitemap>
</sitemapindex>'''

        sitemap_urls = fetcher.parse_sitemap_index(sitemap_index_content)
        
        assert len(sitemap_urls) == 2
        assert 'sitemap-2024-01.xml' in sitemap_urls[0]
        assert 'sitemap-2024-02.xml' in sitemap_urls[1]

    def test_parse_sitemap(self, fetcher):
        """月別サイトマップのパース"""
        sitemap_content = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url>
        <loc>https://spresense.livedoor.blog/archives/40371224.html</loc>
        <lastmod>2026-05-07</lastmod>
    </url>
    <url>
        <loc>https://spresense.livedoor.blog/archives/40371225.html</loc>
        <lastmod>2026-05-08</lastmod>
    </url>
</urlset>'''

        urls = fetcher.parse_sitemap(sitemap_content)
        
        assert len(urls) == 2
        assert urls[0][0] == 'https://spresense.livedoor.blog/archives/40371224.html'
        assert urls[0][1] == '2026-05-07'

    def test_parse_sitemap_non_article_urls(self, fetcher):
        """記事以外の URL は除外"""
        sitemap_content = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url>
        <loc>https://spresense.livedoor.blog/</loc>
        <lastmod>2026-05-07</lastmod>
    </url>
    <url>
        <loc>https://spresense.livedoor.blog/archives/40371224.html</loc>
        <lastmod>2026-05-08</lastmod>
    </url>
</urlset>'''

        urls = fetcher.parse_sitemap(sitemap_content)
        
        # /archives/ がない URL は除外
        assert len(urls) == 1
        assert 'archives' in urls[0][0]

    # --- ID 抽出 テスト ---

    def test_extract_article_id_valid(self, fetcher):
        """有効な URL から ID を抽出"""
        url = 'https://spresense.livedoor.blog/archives/40371224.html'
        article_id = fetcher._extract_article_id(url)
        
        assert article_id == '40371224'

    def test_extract_article_id_invalid(self, fetcher):
        """ID が含まれない URL は None を返す"""
        url = 'https://spresense.livedoor.blog/'
        article_id = fetcher._extract_article_id(url)
        
        assert article_id is None

    def test_extract_article_id_various_formats(self, fetcher):
        """様々なフォーマットの URL をテスト"""
        test_cases = [
            ('https://spresense.livedoor.blog/archives/12345.html', '12345'),
            ('https://spresense.livedoor.blog/archives/999999999.html', '999999999'),
            ('http://spresense.livedoor.blog/archives/40371224.html', '40371224'),
        ]
        
        for url, expected_id in test_cases:
            assert fetcher._extract_article_id(url) == expected_id

    # --- 記事追加 テスト ---

    def test_add_article_success(self, fetcher):
        """記事の追加が成功"""
        article = {
            'article_id': '40371224',
            'url': 'https://spresense.livedoor.blog/archives/40371224.html',
            'title': 'Test',
            'published_at': '2026-05-07T10:30:00+09:00',
            'category': 'Test',
            'source': 'rss',
        }
        
        result = fetcher.add_article(article)
        
        assert result is True
        assert len(fetcher.articles) == 1
        assert fetcher.stats['total_fetched'] == 1

    def test_add_article_duplicate(self, fetcher):
        """重複する URL は無視"""
        article = {
            'article_id': '40371224',
            'url': 'https://spresense.livedoor.blog/archives/40371224.html',
            'title': 'Test',
            'published_at': '2026-05-07T10:30:00+09:00',
            'category': 'Test',
            'source': 'rss',
        }
        
        fetcher.add_article(article)
        result = fetcher.add_article(article)
        
        assert result is False
        assert len(fetcher.articles) == 1
        assert fetcher.stats['duplicate_urls'] == 1

    def test_add_article_statistics(self, fetcher):
        """記事追加時の統計更新"""
        article_rss = {
            'article_id': '1',
            'url': 'https://test.example.com/1',
            'title': 'Test 1',
            'published_at': '2026-05-07T10:30:00+09:00',
            'category': 'Test',
            'source': 'rss',
        }
        
        article_sitemap = {
            'article_id': '2',
            'url': 'https://test.example.com/2',
            'title': 'Test 2',
            'published_at': '2026-05-08T10:30:00+09:00',
            'category': 'Test',
            'source': 'sitemap',
        }
        
        fetcher.add_article(article_rss)
        fetcher.add_article(article_sitemap)
        
        assert fetcher.stats['total_fetched'] == 2
        assert fetcher.stats['rss_fetched'] == 1
        assert fetcher.stats['sitemap_fetched'] == 1

    # --- 月情報抽出 テスト ---

    def test_get_month_from_url(self, fetcher):
        """サイトマップ URL から月情報を抽出"""
        url = 'https://spresense.livedoor.blog/sitemap-2024-05.xml'
        month = fetcher._get_month_from_url(url)
        
        assert month == '2024-05'

    def test_get_month_from_invalid_url(self, fetcher):
        """月情報が含まれない URL は None を返す"""
        url = 'https://example.com/sitemap.xml'
        month = fetcher._get_month_from_url(url)
        
        assert month is None

    # --- Fetch with retry テスト ---

    @patch('fetch_livedoor.requests.Session.get')
    def test_fetch_with_retry_success(self, mock_get, fetcher):
        """正常な Fetch"""
        mock_response = Mock()
        mock_response.text = '<response>Success</response>'
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        result = fetcher.fetch_with_retry('https://example.com/test.xml')
        
        assert result == '<response>Success</response>'
        assert mock_get.call_count == 1

    @patch('fetch_livedoor.requests.Session.get')
    @patch('fetch_livedoor.time.sleep')
    def test_fetch_with_retry_retry_then_success(self, mock_sleep, mock_get, fetcher):
        """最初は失敗してから成功"""
        import requests
        mock_response = Mock()
        mock_response.text = '<response>Success</response>'
        mock_response.raise_for_status = Mock()
        
        # 最初の呼び出しは失敗、2回目は成功
        mock_get.side_effect = [
            requests.RequestException("Network error"),
            mock_response,
        ]
        
        result = fetcher.fetch_with_retry('https://example.com/test.xml', max_retries=2)
        
        assert result == '<response>Success</response>'
        assert mock_get.call_count == 2

    @patch('fetch_livedoor.requests.Session.get')
    def test_fetch_with_retry_max_retries(self, mock_get, fetcher):
        """最大リトライを超える"""
        import requests
        mock_get.side_effect = requests.RequestException("Network error")
        
        result = fetcher.fetch_with_retry('https://example.com/test.xml', max_retries=2)
        
        assert result is None
        assert mock_get.call_count == 2
        assert len(fetcher.stats['errors']) == 1


class TestLivedoorFetcherIntegration:
    """統合テスト（モック使用）"""

    @pytest.fixture
    def fetcher(self):
        return LivedoorFetcher()

    @patch('fetch_livedoor.LivedoorFetcher.fetch_with_retry')
    def test_fetch_all_success(self, mock_fetch, fetcher):
        """全取得の成功ケース"""
        # RSS フィード
        rss_content = '''<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rss="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
    <rss:item>
        <rss:title>RSS Article</rss:title>
        <rss:link>https://spresense.livedoor.blog/archives/40371224.html</rss:link>
        <dc:date>2026-05-07T10:30:00+09:00</dc:date>
    </rss:item>
</rdf:RDF>'''

        # サイトマップインデックス
        sitemap_index_content = '''<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <sitemap>
        <loc>https://spresense.livedoor.blog/sitemap-2026-05.xml</loc>
    </sitemap>
</sitemapindex>'''

        # 月別サイトマップ
        sitemap_content = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url>
        <loc>https://spresense.livedoor.blog/archives/40371225.html</loc>
        <lastmod>2026-05-08</lastmod>
    </url>
</urlset>'''

        # Mock の設定
        mock_fetch.side_effect = [rss_content, sitemap_index_content, sitemap_content]
        
        success = fetcher.fetch_all()
        
        assert success is True
        assert len(fetcher.articles) == 2
        assert fetcher.stats['total_fetched'] == 2
        assert fetcher.stats['rss_fetched'] == 1
        assert fetcher.stats['sitemap_fetched'] == 1

    @patch('fetch_livedoor.LivedoorFetcher.fetch_with_retry')
    def test_fetch_all_no_sitemap(self, mock_fetch, fetcher):
        """サイトマップが取得できない場合は RSS のみ使用"""
        rss_content = '''<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rss="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
    <rss:item>
        <rss:title>RSS Article</rss:title>
        <rss:link>https://spresense.livedoor.blog/archives/40371224.html</rss:link>
        <dc:date>2026-05-07T10:30:00+09:00</dc:date>
    </rss:item>
</rdf:RDF>'''

        # RSS は成功、サイトマップは失敗
        mock_fetch.side_effect = [rss_content, None]
        
        success = fetcher.fetch_all()
        
        assert success is True
        assert len(fetcher.articles) == 1

    def test_save_to_json(self, fetcher, tmp_path):
        """JSON 保存のテスト"""
        # テスト用の記事を追加
        article = {
            'article_id': '40371224',
            'url': 'https://spresense.livedoor.blog/archives/40371224.html',
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00',
            'category': 'Test',
            'source': 'rss',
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
        assert data['articles'][0]['article_id'] == '40371224'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
