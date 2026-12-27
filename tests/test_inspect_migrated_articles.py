#!/usr/bin/env python3
"""
移行済みブログ記事検査のユニットテスト
"""

import sys
import pytest
from pathlib import Path
from bs4 import BeautifulSoup

# scripts ディレクトリをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from article_inspector import ArticleParser, ArticleInspector, Article, IssueFinding


class TestArticleParser:
    """HTML パース機能のテスト"""
    
    def test_parse_hatena_valid_html(self):
        """はてなブログの有効な HTML をパース"""
        html = """
        <html>
        <head>
            <title>Test Article</title>
            <meta property="og:title" content="Test Article Title" />
        </head>
        <body>
            <h1 class="entry-title">Test Article Title</h1>
            <time class="entry-date" datetime="2026-12-24T10:00:00+09:00">2026-12-24</time>
            <div class="entry-content">
                <p>This is the article body.</p>
                <p>Second paragraph with more content.</p>
            </div>
        </body>
        </html>
        """
        
        parser = ArticleParser()
        success, article, error = parser.parse_hatena(html, 'https://example.com/entry/1')
        
        assert success
        assert article.title == 'Test Article Title'
        assert 'article body' in article.text.lower()
        assert article.text_length > 0

    def test_parse_hatena_missing_body(self):
        """本文領域がない場合のエラーハンドリング"""
        html = """
        <html>
        <head><title>Test</title></head>
        <body>
            <h1 class="entry-title">Test Title</h1>
            <!-- entry-content がない -->
        </body>
        </html>
        """
        
        parser = ArticleParser()
        success, article, error = parser.parse_hatena(html, 'https://example.com/entry/1')
        
        assert not success
        assert 'entry-content' in error.lower()

    def test_extract_images(self):
        """画像抽出テスト"""
        html = """
        <div class="entry-content">
            <p>Some text</p>
            <img src="https://example.com/image1.jpg" alt="Image 1" />
            <img src="/image2.jpg" srcset="image2-2x.jpg 2x" />
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_images(content, article, 'https://example.com/entry/1')
        
        assert len(article.images) == 2
        assert article.images[0]['alt'] == 'Image 1'
        assert 'example.com/image1.jpg' in article.images[0]['src']

    def test_extract_legacy_images(self):
        """旧ブログ画像参照の検出"""
        html = """
        <div class="entry-content">
            <img src="https://livedoor-image.cdn.jp/image.jpg" />
            <img src="https://example.com/image.jpg" />
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_images(content, article, 'https://example.com/entry/1')
        
        # livedoor.jp を含む画像
        legacy_imgs = [img for img in article.images if 'livedoor' in img['src']]
        assert len(legacy_imgs) >= 1

    def test_extract_code_blocks(self):
        """コードブロック抽出テスト"""
        html = """
        <div class="entry-content">
            <p>Inline <code>var x = 1</code> code.</p>
            <pre><code>def hello():
    print("Hello")
    return True
</code></pre>
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_code_blocks(content, article)
        
        # <pre> と <code> (インライン)
        assert len(article.code_blocks) >= 2
        
        # <pre> ブロックは複数行
        pre_blocks = [b for b in article.code_blocks if b['type'] == 'pre']
        assert len(pre_blocks) >= 1
        assert pre_blocks[0]['line_count'] >= 3

    def test_extract_legacy_links(self):
        """旧ブログ内部リンク検出"""
        html = """
        <div class="entry-content">
            <p><a href="https://spresense.livedoor.blog/archives/40123456.html">Old Link 1</a></p>
            <p><a href="https://spresense.hatenablog.com/entry/40234567">New Link</a></p>
            <p><a href="https://external.com">External Link</a></p>
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_links(content, article, 'https://example.com/entry/1')
        
        # 旧ブログへのリンクを検出
        legacy_links = [l for l in article.links if l['is_internal_livedoor']]
        assert len(legacy_links) >= 1

    def test_extract_styles(self):
        """スタイル属性抽出"""
        html = """
        <div class="entry-content">
            <p style="color: red;">Red text</p>
            <p style="background-color: yellow;">Yellow bg</p>
            <p>Normal text</p>
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_styles(content, article)
        
        assert len(article.styles) >= 2

    def test_extract_iframes(self):
        """iframe 抽出"""
        html = """
        <div class="entry-content">
            <p>Some content</p>
            <iframe src="https://example.com/embed"></iframe>
            <iframe src="https://richlink.blogsys.jp/api/richlink"></iframe>
        </div>
        """
        
        parser = ArticleParser()
        soup = BeautifulSoup(html, 'html.parser')
        article = Article(url='https://example.com/entry/1')
        content = soup.find('div', class_='entry-content')
        
        parser._extract_iframes(content, article)
        
        assert len(article.iframes) == 2


class TestArticleInspector:
    """記事検査機能のテスト"""
    
    def test_check_title_match(self):
        """タイトル一致テスト"""
        old = Article(url='https://old.com/1', title='Article Title')
        new = Article(url='https://new.com/1', title='Article Title')
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # タイトルが一致する場合、title_diff は検出されない
        title_issues = [i for i in issues if i.issue_type == 'title_diff']
        assert len(title_issues) == 0

    def test_check_title_mismatch(self):
        """タイトル不一致検出"""
        old = Article(url='https://old.com/1', title='Old Title', text='a' * 100)
        old.text_length = 100
        
        new = Article(url='https://new.com/1', title='New Title', text='a' * 100)
        new.text_length = 100
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # タイトルが異なる場合、title_diff を検出
        title_issues = [i for i in issues if i.issue_type == 'title_diff']
        assert len(title_issues) == 1
        assert title_issues[0].severity == 'medium'

    def test_check_text_loss_candidate(self):
        """本文大幅減少の検出"""
        old = Article(url='https://old.com/1', text='a' * 1000)
        old.text_length = 1000
        
        new = Article(url='https://new.com/1', text='b' * 700)
        new.text_length = 700
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 70% に減少した場合、text_loss_candidate を検出
        loss_issues = [i for i in issues if i.issue_type == 'text_loss_candidate']
        assert len(loss_issues) == 1
        assert loss_issues[0].severity == 'high'

    def test_check_image_missing(self):
        """画像欠落検出"""
        old = Article(
            url='https://old.com/1',
            text='text',
            images=[
                {'src': 'img1.jpg', 'alt': ''},
                {'src': 'img2.jpg', 'alt': ''},
            ]
        )
        
        new = Article(
            url='https://new.com/1',
            text='text',
            images=[
                {'src': 'img1.jpg', 'alt': ''},
            ]
        )
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 画像が減少した場合を検出
        image_issues = [i for i in issues if 'image' in i.issue_type.lower()]
        assert len(image_issues) >= 1

    def test_check_legacy_image_host(self):
        """旧画像ホスト参照検出"""
        old = Article(url='https://old.com/1', text='text')
        old.text_length = 10
        
        new = Article(
            url='https://new.com/1',
            text='text',
            images=[
                {'src': 'https://livedoor.jp/img.jpg', 'alt': ''},
            ]
        )
        new.text_length = 10
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # livedoor.jp への参照を検出
        legacy_issues = [i for i in issues if i.issue_type == 'legacy_image_host']
        assert len(legacy_issues) == 1
        assert legacy_issues[0].severity == 'medium'

    def test_check_legacy_internal_link(self):
        """旧ブログ内部リンク検出"""
        old = Article(url='https://old.com/1', text='text')
        new = Article(
            url='https://new.com/1',
            text='text',
            links=[
                {'href': 'https://spresense.livedoor.blog/archives/123.html', 'text': 'link', 'is_internal_livedoor': True, 'is_internal_hatena': False},
            ]
        )
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # livedoor への内部リンクを検出
        legacy_link_issues = [i for i in issues if i.issue_type == 'legacy_internal_link']
        assert len(legacy_link_issues) == 1
        assert legacy_link_issues[0].severity == 'high'

    def test_check_code_missing(self):
        """コードブロック欠落検出"""
        old = Article(
            url='https://old.com/1',
            text='text',
            code_blocks=[
                {'type': 'pre', 'line_count': 10, 'char_count': 100},
                {'type': 'pre', 'line_count': 15, 'char_count': 150},
            ]
        )
        
        new = Article(
            url='https://new.com/1',
            text='text',
            code_blocks=[
                {'type': 'pre', 'line_count': 10, 'char_count': 100},
            ]
        )
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # コードブロックの減少を検出
        code_issues = [i for i in issues if 'code' in i.issue_type.lower()]
        assert len(code_issues) >= 1
        assert any(i.severity == 'high' for i in code_issues)

    def test_overall_status_no_issue(self):
        """問題なし判定"""
        old = Article(url='https://old.com/1', title='Title', text='a' * 100)
        old.text_length = 100
        
        new = Article(url='https://new.com/1', title='Title', text='a' * 100)
        new.text_length = 100
        
        inspector = ArticleInspector({})
        status, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        assert status == 'no_issue_detected'
        assert len(issues) == 0

    def test_overall_status_needs_review(self):
        """要確認判定"""
        old = Article(url='https://old.com/1', text='a' * 1000)
        old.text_length = 1000
        
        new = Article(url='https://new.com/1', text='b' * 700)
        new.text_length = 700
        
        inspector = ArticleInspector({})
        status, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        assert status == 'needs_review'
        assert len(issues) > 0

    def test_overall_status_fetch_error(self):
        """取得失敗判定"""
        old = Article(url='https://old.com/1', text=None)
        new = Article(url='https://new.com/1', text='text')
        new.text_length = 100
        
        inspector = ArticleInspector({})
        status, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        assert status == 'fetch_error'

    def test_check_published_at_same(self):
        """公開日時が同じ場合"""
        old = Article(url='https://old.com/1', title='Title', text='a' * 100, published_at='2026-12-24T10:00:00+09:00')
        old.text_length = 100
        
        new = Article(url='https://new.com/1', title='Title', text='a' * 100, published_at='2026-12-24T14:30:00+09:00')
        new.text_length = 100
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 日付が同じ場合、published_at_diff は検出されない
        date_issues = [i for i in issues if i.issue_type == 'published_at_diff']
        assert len(date_issues) == 0

    def test_check_published_at_diff(self):
        """公開日時が異なる場合"""
        old = Article(url='https://old.com/1', title='Title', text='a' * 100, published_at='2026-12-24T10:00:00+09:00')
        old.text_length = 100
        
        new = Article(url='https://new.com/1', title='Title', text='a' * 100, published_at='2026-12-25T10:00:00+09:00')
        new.text_length = 100
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 日付が異なる場合を検出
        date_issues = [i for i in issues if i.issue_type == 'published_at_diff']
        assert len(date_issues) == 1
        assert date_issues[0].severity == 'medium'

    def test_white_color_detection_hex_fff(self):
        """白色文字検出（#fff）"""
        parser = ArticleParser()
        
        # #fff は白色
        assert parser._is_white_or_light_color('#fff') == True
        assert parser._is_white_or_light_color('#ffffff') == True
        assert parser._is_white_or_light_color('#f0f0f0') == True  # RGB(240, 240, 240)
        assert parser._is_white_or_light_color('#dddddd') == True  # RGB(221, 221, 221) = 220+
        
        # 白に近くない色
        assert parser._is_white_or_light_color('#000000') == False
        assert parser._is_white_or_light_color('#ff0000') == False
        assert parser._is_white_or_light_color('#cccccc') == False  # RGB(204, 204, 204) < 220

    def test_white_color_detection_rgb(self):
        """白色文字検出（rgb）"""
        parser = ArticleParser()
        
        # RGB で白色
        assert parser._is_white_or_light_color('rgb(255, 255, 255)') == True
        assert parser._is_white_or_light_color('rgb(240, 240, 240)') == True
        
        # RGB で非白色
        assert parser._is_white_or_light_color('rgb(0, 0, 0)') == False
        assert parser._is_white_or_light_color('rgb(255, 0, 0)') == False

    def test_white_color_detection_rgba(self):
        """白色文字検出（rgba）"""
        parser = ArticleParser()
        
        # RGBA で白色（透明でない）
        assert parser._is_white_or_light_color('rgba(255, 255, 255, 1.0)') == True
        assert parser._is_white_or_light_color('rgba(240, 240, 240, 0.5)') == True
        
        # RGBA で透明
        assert parser._is_white_or_light_color('rgba(255, 255, 255, 0.0)') == False

    def test_check_white_text_in_new_article(self):
        """新記事の白色文字検出"""
        old = Article(url='https://old.com/1', text='text', title='Title')
        old.text_length = 10
        
        new = Article(url='https://new.com/1', text='text', title='Title')
        new.text_length = 10
        new.styles = [
            {
                'element': 'span',
                'style': 'color: #ffffff;',
                'text_sample': 'sample',
                'color_value': '#ffffff',
                'is_white_or_light': True
            }
        ]
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 白色文字を検出
        white_issues = [i for i in issues if i.issue_type == 'white_text_detected']
        assert len(white_issues) == 1
        assert white_issues[0].severity == 'medium'

    def test_check_code_content_diff(self):
        """コード内容差異の検出"""
        old = Article(url='https://old.com/1', text='text')
        old.text_length = 10
        old.code_blocks = [
            {'type': 'pre', 'line_count': 20, 'char_count': 1000},
        ]
        
        new = Article(url='https://new.com/1', text='text')
        new.text_length = 10
        new.code_blocks = [
            {'type': 'pre', 'line_count': 20, 'char_count': 700},  # 70%
        ]
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # コード内容差異を検出
        code_issues = [i for i in issues if i.issue_type == 'code_content_diff']
        assert len(code_issues) == 1
        assert code_issues[0].severity == 'medium'

    def test_legacy_image_blogimg_host(self):
        """旧画像ホスト（livedoor.blogimg.jp）検出"""
        parser = ArticleParser()
        
        # livedoor.blogimg.jp は旧ホスト
        article = Article(url='https://example.com/entry/1')
        
        # _extract_images 内で is_legacy フラグが設定される
        # ここではダイレクトに検査関数を呼び出す
        old = Article(url='https://old.com/1', text='text')
        old.text_length = 10
        
        new = Article(url='https://new.com/1', text='text')
        new.text_length = 10
        new.images = [
            {'src': 'https://livedoor.blogimg.jp/img.jpg', 'alt': '', 'is_legacy': True},
        ]
        
        inspector = ArticleInspector({})
        _, issues = inspector.inspect_pair(old, new, old.url, new.url)
        
        # 旧ホスト参照を検出
        legacy_issues = [i for i in issues if i.issue_type == 'legacy_image_host']
        assert len(legacy_issues) == 1


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
