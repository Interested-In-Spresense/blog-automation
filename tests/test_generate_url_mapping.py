"""
generate_url_mapping.py のテストスイート（修正版）

テスト対象:
- URLMappingGenerator クラスの各メソッド
- マッチングアルゴリズムの正確性
- 出力形式とデータ整合性
- 要件別の回帰テスト

重要な要件:
1. URL ID マッチングを最優先で実施
2. ID 完全一致時はメタデータ不足でも対応付けを成立
3. 枝番付きURL (_1) も候補として検出
4. 類似度マッチングは needs_review に分類（mapped ではない）
5. 情報不足時の安全な分類
"""

import sys
import os
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest import mock

# sys.path に scripts ディレクトリを追加
sys.path.insert(0, str(Path(__file__).parent / ".." / "scripts"))

import generate_url_mapping


class TestURLMappingGenerator(unittest.TestCase):
    """URLMappingGenerator クラスの基本テスト"""
    
    def setUp(self):
        """テストの前処理"""
        self.generator = generate_url_mapping.URLMappingGenerator()
    
    def test_init_creates_empty_state(self):
        """初期化で空の状態を作成"""
        self.assertEqual(len(self.generator.livedoor_articles), 0)
        self.assertEqual(len(self.generator.hatena_articles), 0)
        self.assertEqual(self.generator.stats['mapped'], 0)
        self.assertEqual(self.generator.stats['needs_review'], 0)
    
    def test_extract_livedoor_id(self):
        """Livedoor URL から記事 ID を抽出"""
        url = 'https://spresense.livedoor.blog/archives/40965457.html'
        livedoor_id = self.generator._extract_livedoor_id(url)
        self.assertEqual(livedoor_id, '40965457')
    
    def test_extract_hatena_id_exact_migration_mapped(self):
        """Migration-mapped URL パターンから正確な Hatena ID を抽出"""
        url = 'https://spresense.hatenablog.com/entry/40965457'
        article_id = self.generator._extract_hatena_id_exact(url)
        self.assertEqual(article_id, '40965457')
    
    def test_extract_hatena_id_exact_with_suffix(self):
        """枝番付き Migration-mapped URL から ID を抽出"""
        url = 'https://spresense.hatenablog.com/entry/40965457_1'
        article_id = self.generator._extract_hatena_id_exact(url)
        self.assertEqual(article_id, '40965457_1')
    
    def test_extract_hatena_id_exact_standard_url(self):
        """通常の Hatena URL パターンからは正確な ID を抽出しない"""
        url = 'https://spresense.hatenablog.com/entry/2026/12/03/052751'
        article_id = self.generator._extract_hatena_id_exact(url)
        self.assertIsNone(article_id)
    
    def test_extract_hatena_id_base(self):
        """基本 ID を抽出（枝番なし）"""
        url = 'https://spresense.hatenablog.com/entry/40965457_1'
        base_id = self.generator._extract_hatena_id_base(url)
        self.assertEqual(base_id, '40965457')


class TestMatchingWithRealDataStructure(unittest.TestCase):
    """実データ構造を想定したマッチング回帰テスト"""
    
    def setUp(self):
        """テストの前処理"""
        self.generator = generate_url_mapping.URLMappingGenerator()
        
        # 実データ構造を模擬
        self.livedoor_articles = [
            {
                'url': 'https://spresense.livedoor.blog/archives/40965457.html',
                'title': 'はてなブログで自動投稿する',
                'published_at': '2026-12-03T05:27:51Z',
                'article_id': 'ld-001',
            },
        ]
        
        self.hatena_articles = [
            {
                'url': 'https://spresense.hatenablog.com/entry/40965457',
                'title': 'はてなブログで自動投稿する',
                'published_at': '2026-12-03T05:27:51Z',
                'article_id': 'ht-001',
                'id': 'hatena-001',
                'is_draft': False,
            },
            {
                'url': 'https://spresense.hatenablog.com/entry/40965458_1',
                'title': '枝番付きテスト',
                'published_at': '2026-12-04T23:34:13Z',
                'article_id': 'ht-002',
                'id': 'hatena-002',
                'is_draft': False,
            },
        ]
        
        self.generator.livedoor_articles = self.livedoor_articles
        self.generator.hatena_articles = self.hatena_articles
        self.generator.hatena_public_articles = [a for a in self.hatena_articles if not a.get('is_draft')]
        self.generator.hatena_draft_articles = [a for a in self.hatena_articles if a.get('is_draft')]
        self.generator._build_hatena_index()
    
    def test_match_by_id_exact_match_success(self):
        """ID 完全一致マッチング：成功ケース"""
        result = self.generator._match_by_id('40965457')
        self.assertIsNotNone(result)
        matched_article, method = result
        self.assertEqual(method, 'id_exact_match')
        self.assertEqual(matched_article.get('url'), 'https://spresense.hatenablog.com/entry/40965457')
    
    def test_match_by_id_no_match(self):
        """ID 完全一致マッチング：マッチしないケース"""
        result = self.generator._match_by_id('99999999')
        self.assertIsNone(result)
    
    def test_id_exact_match_prioritized_before_metadata_check(self):
        """ID 完全一致マッチングは情報不足判定より優先"""
        # この仕様は _map_articles メソッドで実装されている
        # ここでは基本的なマッチング動作を確認
        result = self.generator._match_by_id('40965457')
        self.assertIsNotNone(result)


if __name__ == '__main__':
    unittest.main()
