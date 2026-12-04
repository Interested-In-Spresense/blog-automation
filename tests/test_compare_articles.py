#!/usr/bin/env python3
"""
compare_articles.py のユニットテスト
"""

import pytest
from pathlib import Path
from datetime import datetime
import json
import sys
import tempfile

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from compare_articles import ArticleComparator


class TestArticleComparator:
    """ArticleComparator のテストクラス"""

    @pytest.fixture
    def comparator(self):
        """テスト用の Comparator インスタンスを作成"""
        return ArticleComparator()

    @pytest.fixture
    def temp_data_dir(self):
        """テンポラリデータディレクトリ"""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)

    # --- テキスト正規化テスト ---

    def test_normalize_text_basic(self, comparator):
        """テキスト正規化の基本"""
        text = "  Test Article  "
        normalized = comparator._normalize_text(text)
        
        assert normalized == "test article"

    def test_normalize_text_case_insensitive(self, comparator):
        """大文字小文字の正規化"""
        test_cases = [
            ("Test", "test"),
            ("TEST", "test"),
            ("TeSt", "test"),
        ]
        
        for text, expected in test_cases:
            assert comparator._normalize_text(text) == expected

    # --- 日時パース テスト ---

    def test_parse_datetime_iso8601(self, comparator):
        """ISO 8601 形式の日時パース"""
        dt_str = "2026-05-07T10:30:00+09:00"
        dt = comparator._parse_datetime(dt_str)
        
        assert dt is not None
        assert dt.year == 2026
        assert dt.month == 5
        assert dt.day == 7

    def test_parse_datetime_various_formats(self, comparator):
        """様々な日時形式をパース"""
        test_cases = [
            "2026-05-07T10:30:00+09:00",
            "2026-05-07T10:30:00Z",
            "2026-05-07T10:30:00",
        ]
        
        for dt_str in test_cases:
            dt = comparator._parse_datetime(dt_str)
            assert dt is not None

    def test_parse_datetime_invalid(self, comparator):
        """不正な日時文字列"""
        dt = comparator._parse_datetime("invalid")
        
        assert dt is None

    # --- ID 抽出 テスト ---

    def test_extract_livedoor_id(self, comparator):
        """Livedoor URL から ID を抽出"""
        url = "https://spresense.livedoor.blog/archives/40371224.html"
        article_id = comparator._extract_livedoor_id(url)
        
        assert article_id == "40371224"

    def test_extract_livedoor_id_invalid(self, comparator):
        """ID が含まれない Livedoor URL"""
        url = "https://spresense.livedoor.blog/"
        article_id = comparator._extract_livedoor_id(url)
        
        assert article_id is None

    def test_extract_hatena_id(self, comparator):
        """Hatena URL から ID を抽出"""
        url = "https://spresense.hatenablog.com/entry/40371224"
        article_id = comparator._extract_hatena_id(url)
        
        assert article_id == "40371224"

    def test_extract_hatena_id_invalid(self, comparator):
        """ID が含まれない Hatena URL"""
        url = "https://spresense.hatenablog.com/"
        article_id = comparator._extract_hatena_id(url)
        
        assert article_id is None

    # --- URL マッチング テスト ---

    def test_match_by_url_success(self, comparator):
        """URL マッチが成功"""
        livedoor = {
            'url': 'https://spresense.livedoor.blog/archives/40371224.html'
        }
        hatena = {
            'url': 'https://spresense.hatenablog.com/entry/40371224'
        }
        
        result = comparator._match_by_url(livedoor, hatena)
        
        assert result is True

    def test_match_by_url_mismatch(self, comparator):
        """URL マッチが失敗"""
        livedoor = {
            'url': 'https://spresense.livedoor.blog/archives/40371224.html'
        }
        hatena = {
            'url': 'https://spresense.hatenablog.com/entry/40371225'
        }
        
        result = comparator._match_by_url(livedoor, hatena)
        
        assert result is False

    # --- タイトル + 日時 マッチング テスト ---

    def test_match_by_title_and_date_exact_match(self, comparator):
        """タイトルと日時が完全に一致"""
        livedoor = {
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        
        is_match, reason = comparator._match_by_title_and_date(livedoor, hatena)
        
        assert is_match is True
        assert reason == "title_date_exact"

    def test_match_by_title_and_date_month_match(self, comparator):
        """タイトルが一致し、年月が一致"""
        livedoor = {
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Test Article',
            'published_at': '2026-05-15T14:00:00+09:00'
        }
        
        is_match, reason = comparator._match_by_title_and_date(livedoor, hatena)
        
        assert is_match is True
        assert reason == "title_date_month"

    def test_match_by_title_and_date_title_mismatch(self, comparator):
        """タイトルが異なる"""
        livedoor = {
            'title': 'Article A',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Article B',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        
        is_match, reason = comparator._match_by_title_and_date(livedoor, hatena)
        
        assert is_match is False

    def test_match_by_title_and_date_month_mismatch(self, comparator):
        """タイトルが一致するが、月が異なる"""
        livedoor = {
            'title': 'Test Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Test Article',
            'published_at': '2026-06-15T14:00:00+09:00'
        }
        
        is_match, reason = comparator._match_by_title_and_date(livedoor, hatena)
        
        assert is_match is False

    # --- 差異検出 テスト ---

    def test_detect_differences_title_mismatch(self, comparator):
        """タイトルが異なる場合の差異検出"""
        livedoor = {
            'title': 'Article A',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Article B',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        
        differences = comparator._detect_differences(livedoor, hatena, "url_match")
        
        assert 'title_mismatch' in differences

    def test_detect_differences_date_diff_large(self, comparator):
        """投稿日が大きく異なる場合の差異検出"""
        livedoor = {
            'title': 'Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Article',
            'published_at': '2026-05-20T10:30:00+09:00'
        }
        
        differences = comparator._detect_differences(livedoor, hatena, "url_match")
        
        assert any('date_diff' in d for d in differences)

    def test_detect_differences_no_difference(self, comparator):
        """差異がない場合"""
        livedoor = {
            'title': 'Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        hatena = {
            'title': 'Article',
            'published_at': '2026-05-07T10:30:00+09:00'
        }
        
        differences = comparator._detect_differences(livedoor, hatena, "url_match")
        
        assert len(differences) == 0

    # --- JSON 読み込み テスト ---

    def test_load_livedoor_articles(self, comparator, temp_data_dir):
        """Livedoor JSON の読み込み"""
        data = {
            'articles': [
                {
                    'article_id': '1',
                    'url': 'https://spresense.livedoor.blog/archives/1.html',
                    'title': 'Article 1',
                    'published_at': '2026-05-07T10:30:00+09:00',
                    'category': 'Test',
                    'source': 'rss',
                }
            ]
        }
        
        file_path = temp_data_dir / "livedoor-articles.json"
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        
        result = comparator.load_livedoor_articles(file_path)
        
        assert result is True
        assert len(comparator.livedoor_articles) == 1
        assert comparator.stats['total_livedoor'] == 1

    def test_load_hatena_articles(self, comparator, temp_data_dir):
        """Hatena JSON の読み込み"""
        data = {
            'articles': [
                {
                    'article_id': 'urn:uuid:1',
                    'url': 'https://spresense.hatenablog.com/entry/1',
                    'title': 'Article 1',
                    'published_at': '2026-05-07T10:30:00+09:00',
                    'updated_at': '2026-05-07T10:30:00+09:00',
                    'is_draft': False,
                    'categories': [],
                }
            ]
        }
        
        file_path = temp_data_dir / "hatena-articles.json"
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        
        result = comparator.load_hatena_articles(file_path)
        
        assert result is True
        assert len(comparator.hatena_articles) == 1
        assert comparator.stats['total_hatena'] == 1
        assert comparator.stats['hatena_published'] == 1

    def test_load_articles_file_not_found(self, comparator, temp_data_dir):
        """ファイルが存在しない場合"""
        result = comparator.load_livedoor_articles(
            temp_data_dir / "nonexistent.json"
        )
        
        assert result is False


class TestArticleComparatorIntegration:
    """統合テスト"""

    @pytest.fixture
    def comparator_with_data(self, tmp_path):
        """テストデータを含む Comparator"""
        comparator = ArticleComparator()
        
        # Livedoor データ
        livedoor_data = {
            'articles': [
                {
                    'article_id': '40371224',
                    'url': 'https://spresense.livedoor.blog/archives/40371224.html',
                    'title': 'Test Article',
                    'published_at': '2026-05-07T10:30:00+09:00',
                    'category': 'SPRESENSE',
                    'source': 'rss',
                },
                {
                    'article_id': '40371225',
                    'url': 'https://spresense.livedoor.blog/archives/40371225.html',
                    'title': 'Unmatched Article',
                    'published_at': '2026-05-08T10:30:00+09:00',
                    'category': 'SPRESENSE',
                    'source': 'sitemap',
                },
            ]
        }
        
        # Hatena データ
        hatena_data = {
            'articles': [
                {
                    'article_id': 'urn:uuid:1',
                    'url': 'https://spresense.hatenablog.com/entry/40371224',
                    'title': 'Test Article',
                    'published_at': '2026-05-07T10:30:00+09:00',
                    'updated_at': '2026-05-07T10:30:00+09:00',
                    'is_draft': False,
                    'categories': ['SPRESENSE'],
                },
                {
                    'article_id': 'urn:uuid:2',
                    'url': 'https://spresense.hatenablog.com/entry/newpost',
                    'title': 'New Post',
                    'published_at': '2026-05-10T10:30:00+09:00',
                    'updated_at': '2026-05-10T10:30:00+09:00',
                    'is_draft': False,
                    'categories': [],
                },
            ]
        }
        
        livedoor_file = tmp_path / "livedoor-articles.json"
        hatena_file = tmp_path / "hatena-articles.json"
        
        with open(livedoor_file, 'w', encoding='utf-8') as f:
            json.dump(livedoor_data, f)
        
        with open(hatena_file, 'w', encoding='utf-8') as f:
            json.dump(hatena_data, f)
        
        comparator.load_livedoor_articles(livedoor_file)
        comparator.load_hatena_articles(hatena_file)
        
        return comparator

    def test_compare_all_url_match(self, comparator_with_data):
        """URL マッチで照合"""
        comparator_with_data.compare_all()
        
        # 最初の記事は URL マッチ
        assert comparator_with_data.stats['matched'] >= 1
        assert comparator_with_data.stats['url_matched'] >= 1

    def test_compare_all_unmatched(self, comparator_with_data):
        """未移行記事の検出"""
        comparator_with_data.compare_all()
        
        # 2 番目の記事は未移行
        assert comparator_with_data.stats['unmatched_livedoor'] >= 1

    def test_compare_all_new_articles(self, comparator_with_data):
        """Hatena のみの新規記事検出"""
        comparator_with_data.compare_all()
        
        # New Post は新規
        assert comparator_with_data.stats['new_hatena'] >= 1

    def test_save_to_csv(self, comparator_with_data, tmp_path):
        """CSV 保存"""
        comparator_with_data.compare_all()
        
        output_file = tmp_path / "comparison.csv"
        comparator_with_data.save_to_csv(output_file)
        
        assert output_file.exists()
        
        with open(output_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        assert 'livedoor_id' in content
        assert 'hatena_id' in content
        assert 'status' in content

    def test_save_to_markdown(self, comparator_with_data, tmp_path):
        """Markdown レポート保存"""
        comparator_with_data.compare_all()
        
        output_file = tmp_path / "comparison.md"
        comparator_with_data.save_to_markdown(output_file)
        
        assert output_file.exists()
        
        with open(output_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        assert '# ブログ記事照合レポート' in content
        assert '統計情報' in content
        assert '移行済み' in content

    def test_consistency_check_no_double_counting(self, comparator_with_data):
        """整合性チェック：二重集計がないことを確認"""
        comparator_with_data.compare_all()
        
        # 統計値を取得
        matched = comparator_with_data.stats['matched']
        needs_review = comparator_with_data.stats['needs_review']
        unmatched = comparator_with_data.stats['unmatched_livedoor']
        total_livedoor = comparator_with_data.stats['total_livedoor']
        
        # 移行済み、要確認、未移行の合計が Livedoor 記事数と一致
        total = matched + needs_review + unmatched
        assert total == total_livedoor, \
            f"Double counting detected: {matched} + {needs_review} + {unmatched} = {total}, expected {total_livedoor}"
    
    def test_consistency_check_matched_and_needs_review_disjoint(self, comparator_with_data):
        """整合性チェック：移行済みと要確認が重複していないことを確認"""
        comparator_with_data.compare_all()
        
        # matched と needs_review の記事 ID が重複していないことを確認
        matched_ids = set()
        needs_review_ids = set()
        
        for result in comparator_with_data.comparison_results:
            if result['status'] == 'matched':
                matched_ids.add(result['livedoor_id'])
            elif result['status'] == 'needs_review':
                needs_review_ids.add(result['livedoor_id'])
        
        # 重複がないことを確認
        overlap = matched_ids & needs_review_ids
        assert len(overlap) == 0, f"Found overlapping articles between matched and needs_review: {overlap}"


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
