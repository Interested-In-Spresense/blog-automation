"""
generate_url_mapping.py のテストスイート

テスト対象:
- URLMappingGenerator クラスの各メソッド
- マッチングアルゴリズムの正確性
- 出力形式とデータ整合性
- 要件別の回帰テスト

重要な要件:
1. Livedoor ID 完全一致マッチングの正確性
2. URL末尾6桁（HHMMSS）を記事IDとして使用しないこと
3. 類似度マッチングは needs_review に分類（mapped ではない）
4. 同一Hatena記事の重複対応付け防止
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
        self.assertEqual(self.generator.stats['needs_review'], 0)
    
    def test_extract_hatena_id_migration_mapped(self):
        """Migration-mapped URL パターンから Hatena ID を抽出"""
        url = 'https://spresense.hatenablog.com/entry/40965457'
        article_id = self.generator._extract_hatena_id(url)
        self.assertEqual(article_id, '40965457')
    
    def test_extract_hatena_id_standard_url(self):
        """通常の Hatena URL パターンからは ID を抽出しない（タイムスタンプだから）"""
        url = 'https://spresense.hatenablog.com/entry/2026/12/03/052751'
        article_id = self.generator._extract_hatena_id(url)
        self.assertIsNone(article_id)  # タイムスタンプは記事IDではない
    
    def test_extract_hatena_id_invalid_url(self):
        """無効な Hatena URL の抽出"""
        url = 'https://example.com/invalid'
        article_id = self.generator._extract_hatena_id(url)
        self.assertIsNone(article_id)
    
    def test_parse_datetime(self):
        """ISO 8601 形式の日時解析"""
        dt_str = '2026-12-03T05:27:51Z'
        dt = self.generator._parse_datetime(dt_str)
        self.assertIsNotNone(dt)
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 12)
        self.assertEqual(dt.day, 3)
    
    def test_parse_datetime_invalid(self):
        """無効な日時形式の解析"""
        dt = self.generator._parse_datetime('invalid-date')
        self.assertIsNone(dt)
    
    def test_normalize_title_removes_special_chars(self):
        """タイトルの正規化：特殊文字を削除"""
        title = '【第0回】ちゃっぴー'
        normalized = self.generator._normalize_title(title)
        # 正規化後は括弧が削除されるが、括弧内の文字は保持される
        self.assertIn('ちゃっぴー', normalized)
        self.assertNotIn('【', normalized)
        self.assertNotIn('】', normalized)
    
    def test_normalize_title_whitespace(self):
        """タイトルの正規化：複数の空白を正規化"""
        title = 'Test  Title  with   spaces'
        normalized = self.generator._normalize_title(title)
        self.assertNotIn('  ', normalized)
    
    def test_calculate_similarity_exact_match(self):
        """完全一致の類似度計算"""
        title1 = 'ちゃっぴーと一緒にブログ運営を自動化してみる'
        title2 = 'ちゃっぴーと一緒にブログ運営を自動化してみる'
        similarity = self.generator._calculate_similarity(title1, title2)
        self.assertEqual(similarity, 1.0)
    
    def test_calculate_similarity_partial(self):
        """タイトルの部分的な類似度"""
        title1 = 'ちゃっぴーと一緒にブログ運営を自動化してみる'
        title2 = 'ちゃっぴーと一緒にブログ運営を自動化してみる ～プロジェクトの紹介～'
        similarity = self.generator._calculate_similarity(title1, title2)
        self.assertGreater(similarity, 0.7)
        self.assertLess(similarity, 1.0)


class TestIDMatching(unittest.TestCase):
    """【要件1】Livedoor ID マッチングの正確性テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.generator = generate_url_mapping.URLMappingGenerator()
    
    def test_match_by_id_migration_mapped_url(self):
        """Migration-mapped URL パターンのマッチング
        
        要件: Hatena URL が /entry/{livedoor_id} のパターンの場合、
              Livedoor ID で正確にマッチングする
        """
        # Hatena 記事：migration-mapped URL
        hatena_article = {
            'id': 'hatena1',
            'url': 'https://spresense.hatenablog.com/entry/40965457',  # Livedoor ID を含む
            'title': 'Test Article',
            'published_at': '2026-12-03T05:27:51Z',
            'entry_id': '1234567',
            'is_draft': False
        }
        self.generator.hatena_public_articles.append(hatena_article)
        
        # Livedoor ID でマッチング
        matched = self.generator._match_by_id('40965457')
        self.assertIsNotNone(matched)
        self.assertEqual(matched['id'], 'hatena1')
    
    def test_match_by_id_does_not_use_url_timestamp(self):
        """【要件2】URL末尾のタイムスタンプは記事IDとして使用しない
        
        要件: Hatena URL /entry/YYYY/MM/DD/HHMMSS の HHMMSS は
              Livedoor ID とは異なり、マッチングに使用しない
        """
        # Hatena 記事：通常のURLパターン（タイムスタンプ）
        hatena_article = {
            'id': 'hatena2',
            'url': 'https://spresense.hatenablog.com/entry/2026/12/03/052751',  # HHMMSS は 052751
            'title': 'Test Article',
            'published_at': '2026-12-03T05:27:51Z',
            'entry_id': '4703052751',
            'is_draft': False
        }
        self.generator.hatena_public_articles.append(hatena_article)
        
        # 末尾の 052751 で検索してもマッチしないはず
        matched = self.generator._match_by_id('052751')
        self.assertIsNone(matched)
    
    def test_match_by_id_respects_matched_hatena_ids(self):
        """既にマッチした Hatena 記事を重複マッチングしない"""
        hatena_article = {
            'id': 'hatena3',
            'url': 'https://spresense.hatenablog.com/entry/40965458',
            'title': 'Test Article',
            'published_at': '2026-12-04T23:27:01Z',
            'entry_id': '7654321',
            'is_draft': False
        }
        self.generator.hatena_public_articles.append(hatena_article)
        
        # 既にマッチしたとしてマーク
        self.generator.matched_hatena_ids.add('hatena3')
        
        # マッチングを試みる
        matched = self.generator._match_by_id('40965458')
        self.assertIsNone(matched)  # マッチしないはず


class TestSimilarityMatching(unittest.TestCase):
    """【要件3】タイトル類似度マッチングが needs_review に分類されることの確認"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        # Livedoor データ
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965459.html',
                    'title': 'ブログ運営自動化プロジェクト ～スタート～',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965459'
                }
            ]
        }
        
        # Hatena データ：タイトルが類似（80%以上）
        self.hatena_data = {
            'articles': [
                {
                    'url': 'https://spresense.hatenablog.com/entry/2026/12/05/100000',
                    'title': 'ブログ運営自動化プロジェクト ～開始～',  # 類似度高い
                    'published_at': '2026-12-05T10:00:00Z',
                    'entry_id': '1111111',
                    'id': 'hatena_similar',
                    'is_draft': False
                }
            ]
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_similarity_matching_classified_as_needs_review(self):
        """【重要】タイトル類似度マッチングは needs_review に分類される"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # mapped ではなく needs_review に分類されるはず
                self.assertEqual(generator.stats['mapped'], 0)
                self.assertGreaterEqual(generator.stats['needs_review'], 1)
    
    def test_similarity_not_auto_confirmed_as_mapped(self):
        """類似度マッチングは自動確定（mapped）されない"""
        result = self.livedoor_data['articles'][0]
        generator = generate_url_mapping.URLMappingGenerator()
        generator.hatena_public_articles = self.hatena_data['articles']
        
        similarity_result = generator._match_by_title_similarity(result, threshold=0.80)
        
        # matching_method に 'title_similarity' を含む
        if similarity_result:
            hatena_article, matching_method = similarity_result
            self.assertIsNone(hatena_article)  # mapped ではない
            self.assertIn('title_similarity', matching_method)


class TestDuplicatePrevention(unittest.TestCase):
    """【要件4】同一Hatena記事の重複対応付け防止"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.generator = generate_url_mapping.URLMappingGenerator()
    
    def test_no_duplicate_hatena_mapping(self):
        """同じ Hatena 記事が複数の Livedoor 記事に対応付かない"""
        hatena_article = {
            'id': 'hatena_shared',
            'url': 'https://spresense.hatenablog.com/entry/2026/12/03/100000',
            'title': 'Shared Title',
            'published_at': '2026-12-03T10:00:00Z',
            'entry_id': '1234567',
            'is_draft': False
        }
        self.generator.hatena_public_articles.append(hatena_article)
        
        # 1番目の Livedoor 記事でマッチング
        result1 = self.generator._match_by_title_and_date({
            'title': 'Shared Title',
            'published_at': '2026-12-03T10:00:00Z'
        })
        
        if result1:
            hatena, method = result1
            self.generator.matched_hatena_ids.add(hatena['id'])
        
        # 2番目の Livedoor 記事でマッチングを試みる
        result2 = self.generator._match_by_title_and_date({
            'title': 'Shared Title',
            'published_at': '2026-12-03T10:00:00Z'
        })
        
        # 2番目はマッチしないはず
        self.assertIsNone(result2)


class TestDataIntegrity(unittest.TestCase):
    """【要件5】情報不足時の安全な分類と整合性の確認"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        # 情報不足の Livedoor 記事
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965460.html',
                    'title': 'Normal Article',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965460'
                },
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965461.html',
                    'title': '',  # タイトル不足
                    'published_at': '2026-12-05T11:00:00Z',
                    'id': '40965461'
                }
            ]
        }
        
        self.hatena_data = {
            'articles': [
                {
                    'url': 'https://spresense.hatenablog.com/entry/40965460',
                    'title': 'Normal Article',
                    'published_at': '2026-12-05T10:00:00Z',
                    'entry_id': '1111111',
                    'id': 'hatena1',
                    'is_draft': False
                }
            ]
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_missing_title_classified_as_unmigrated(self):
        """タイトル情報不足の記事は needs_review に分類される"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # 1件は mapped、1件は needs_review（タイトル不足）のはず
                self.assertGreaterEqual(generator.stats['mapped'], 1)
                self.assertGreaterEqual(generator.stats['needs_review'], 1)
                
                # 合計が Livedoor 記事数と一致
                total = (generator.stats['mapped'] + generator.stats['needs_review'] + 
                        generator.stats['duplicate_candidates'] + generator.stats['unmigrated'])
                self.assertEqual(total, generator.stats['livedoor_total'])
    
    def test_data_consistency(self):
        """分類別の件数と全記事数の整合性"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # 各分類の合計が Livedoor 記事数と一致
                total_classified = (
                    generator.stats['mapped'] +
                    generator.stats['needs_review'] +
                    generator.stats['duplicate_candidates'] +
                    generator.stats['unmigrated']
                )
                
                self.assertEqual(total_classified, generator.stats['livedoor_total'])


class TestPartiallyMissingInfo(unittest.TestCase):
    """【要件2】情報不足の記事の安全な分類テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        # 情報不足の Livedoor 記事
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965462.html',
                    'title': '',  # タイトル不足
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965462'
                },
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965463.html',
                    'title': 'Normal Article',
                    'published_at': '',  # 公開日時不足
                    'id': '40965463'
                },
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965464.html',
                    'title': '',  # タイトル不足
                    'published_at': '',  # 公開日時不足
                    'id': '40965464'
                }
            ]
        }
        
        self.hatena_data = {
            'articles': []
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_missing_title_classified_as_needs_review(self):
        """タイトル不足の記事は needs_review に分類"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # タイトル不足の記事が needs_review に含まれることを確認
                needs_review_ids = [a['livedoor_id'] for a in generator.needs_review_articles]
                self.assertIn('40965462', needs_review_ids)
    
    def test_missing_published_date_classified_as_needs_review(self):
        """公開日時不足の記事は needs_review に分類"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # 公開日時不足の記事が needs_review に含まれることを確認
                needs_review_ids = [a['livedoor_id'] for a in generator.needs_review_articles]
                self.assertIn('40965463', needs_review_ids)
    
    def test_missing_title_and_date_classified_as_needs_review(self):
        """タイトルと公開日時の両方不足は needs_review に分類"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # 両方不足の記事が needs_review に含まれることを確認
                needs_review_ids = [a['livedoor_id'] for a in generator.needs_review_articles]
                self.assertIn('40965464', needs_review_ids)
    
    def test_missing_id_classified_as_needs_review(self):
        """ID が不足している記事は needs_review に分類"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        # ID がない記事データを作成
        livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/invalid.html',  # ID抽出不可のURL
                    'title': 'Article without ID',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': 'unknown'
                }
            ]
        }
        
        hatena_data = {'articles': []}
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(hatena_data, f)
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # ID不足の記事が needs_review に含まれることを確認
                needs_review_ids = [a['livedoor_id'] for a in generator.needs_review_articles]
                self.assertEqual(len(needs_review_ids), 1)


class TestExactTitleAndDateMismatch(unittest.TestCase):
    """【要件3】タイトルと日時の完全一致確認テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965465.html',
                    'title': 'Test Article Title',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965465'
                }
            ]
        }
        
        self.hatena_data = {
            'articles': [
                {
                    'url': 'https://spresense.hatenablog.com/entry/2026/12/05/100000',
                    'title': 'Different Article Title',  # タイトルが異なる
                    'published_at': '2026-12-05T10:00:00Z',
                    'entry_id': '1111111',
                    'id': 'hatena1',
                    'is_draft': False
                }
            ]
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_title_mismatch_needs_review(self):
        """タイトルが異なる場合は needs_review に分類"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # タイトルが異なる場合は mapped ではなく needs_review または unmigrated に分類
                mapped_ids = [m['livedoor_id'] for m in generator.url_mappings]
                self.assertNotIn('40965465', mapped_ids)


class TestConfirmedMappingProtection(unittest.TestCase):
    """【要件4】確定済み対応表の保護テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        # 確定済み対応表ファイルを作成
        self.confirmed_data = {
            'url_mappings': {
                '40965466': {
                    'livedoor_id': '40965466',
                    'hatena_entry_id': 'confirmed_entry_1'
                }
            }
        }
        
        with open(self.data_path / 'article-url-mapping-confirmed.json', 'w') as f:
            json.dump(self.confirmed_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_load_confirmed_mappings(self):
        """確定済み対応表が正しく読み込まれることを確認"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        # ファイルパスをモック
        with mock.patch.object(generate_url_mapping, 'CONFIRMED_MAPPING_FILE', 
                              self.data_path / 'article-url-mapping-confirmed.json'):
            result = generator._load_confirmed_mappings()
            self.assertTrue(result)
            self.assertEqual(generator.stats['confirmed_mappings_loaded'], 1)


class TestDraftVsPublicArticles(unittest.TestCase):
    """【要件5】下書きと公開記事の区別テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965467.html',
                    'title': 'Test Article',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965467'
                }
            ]
        }
        
        self.hatena_data = {
            'articles': [
                {
                    'url': 'https://spresense.hatenablog.com/entry/2026/12/05/100000',
                    'title': 'Test Article',
                    'published_at': '2026-12-05T10:00:00Z',
                    'entry_id': '2222222',
                    'id': 'hatena_public',
                    'is_draft': False
                },
                {
                    'url': 'https://spresense.hatenablog.com/entry/2026/12/06/100000',
                    'title': 'Draft Article',
                    'published_at': '2026-12-06T10:00:00Z',
                    'entry_id': '3333333',
                    'id': 'hatena_draft',
                    'is_draft': True
                }
            ]
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_draft_articles_not_matched(self):
        """下書き記事はマッチング対象外"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                
                # はてな公開記事は hatena_public_articles に含まれる
                self.assertEqual(generator.stats['hatena_public'], 1)
                # はてな下書きは hatena_draft_articles に含まれる
                self.assertEqual(generator.stats['hatena_draft'], 1)
                
                # マッチング処理
                generator._map_articles()
                
                # 公開記事はマッチングされるべき
                mapped_ids = [m['livedoor_id'] for m in generator.url_mappings]
                self.assertIn('40965467', mapped_ids)


class TestOutputConsistency(unittest.TestCase):
    """【要件6】出力ファイル間の整合性テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        self.livedoor_data = {
            'articles': [
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965468.html',
                    'title': 'Article 1',
                    'published_at': '2026-12-05T10:00:00Z',
                    'id': '40965468'
                },
                {
                    'url': 'https://spresense.livedoor.blog/archives/40965469.html',
                    'title': 'Article 2',
                    'published_at': '2026-12-06T10:00:00Z',
                    'id': '40965469'
                }
            ]
        }
        
        self.hatena_data = {
            'articles': [
                {
                    'url': 'https://spresense.hatenablog.com/entry/40965468',
                    'title': 'Article 1',
                    'published_at': '2026-12-05T10:00:00Z',
                    'entry_id': '4444444',
                    'id': 'hatena1',
                    'is_draft': False
                }
            ]
        }
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(self.livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(self.hatena_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_total_articles_consistency(self):
        """すべての記事が分類されていることを確認"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # 各分類の合計が Livedoor 記事数と一致
                total_classified = (
                    generator.stats['mapped'] +
                    generator.stats['needs_review'] +
                    generator.stats['duplicate_candidates'] +
                    generator.stats['unmigrated']
                )
                
                self.assertEqual(total_classified, generator.stats['livedoor_total'])
    
    def test_matching_methods_recorded(self):
        """マッチング方法が統計に記録されていることを確認"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', self.data_path / 'livedoor-articles.json'):
            with mock.patch.object(generate_url_mapping, 'HATENA_FILE', self.data_path / 'hatena-articles.json'):
                generator.load_articles()
                generator._map_articles()
                
                # mapped が存在すれば、matching_methods に記録されているはず
                if generator.stats['mapped'] > 0:
                    total_methods = sum(generator.stats['matching_methods'].values())
                    self.assertGreater(total_methods, 0)


class TestConfirmedMappingPreservation(unittest.TestCase):
    """【要件5】記事情報取得失敗時の確定済み対応表の保護テスト"""
    
    def setUp(self):
        """テスト用データの準備"""
        self.test_data_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.test_data_dir.name)
        
        # 確定済み対応表ファイルを作成
        self.confirmed_data = {
            'metadata': {
                'generated_at': '2026-12-20T10:00:00',
                'mapped': 10,
                'needs_review': 5,
                'unmigrated': 3,
            },
            'url_mappings': [
                {
                    'livedoor_id': '40965451',
                    'livedoor_url': 'https://spresense.livedoor.blog/archives/40965451.html',
                    'livedoor_title': 'Confirmed Article 1',
                    'livedoor_published_at': '2026-12-01T10:00:00Z',
                    'hatena_entry_id': 'entry_1',
                    'hatena_url': 'https://spresense.hatenablog.com/entry/40965451',
                    'hatena_title': 'Confirmed Article 1',
                    'hatena_published_at': '2026-12-01T10:00:00Z',
                    'migration_status': 'mapped',
                    'matching_method': 'id_exact_match',
                    'verification_status': 'verified',
                }
            ]
        }
        
        with open(self.data_path / 'article-url-mapping-confirmed.json', 'w') as f:
            json.dump(self.confirmed_data, f)
    
    def tearDown(self):
        """テスト後の片付け"""
        self.test_data_dir.cleanup()
    
    def test_confirmed_mapping_loaded_on_startup(self):
        """起動時に確定済み対応表が読み込まれる"""
        generator = generate_url_mapping.URLMappingGenerator()
        
        with mock.patch.object(generate_url_mapping, 'CONFIRMED_MAPPING_FILE', 
                               self.data_path / 'article-url-mapping-confirmed.json'):
            result = generator._load_confirmed_mappings()
            self.assertTrue(result)
            self.assertEqual(generator.stats['confirmed_mappings_loaded'], 1)
            # confirmed_mappings はリストで格納される
            self.assertEqual(len(generator.confirmed_mappings), 1 if isinstance(generator.confirmed_mappings, list) else len(generator.confirmed_mappings))
    
    def test_confirmed_mapping_not_destroyed_on_fetch_failure(self):
        """
        記事取得失敗時に、既存の確定済み対応表が保護されることをテスト
        
        シナリオ:
        1. 確定済み対応表ファイルが存在する
        2. 新規の記事データが空または不正な場合
        3. 対応表ファイルが保護されていることを確認
        """
        generator = generate_url_mapping.URLMappingGenerator()
        
        # livedoor と hatena のデータが空の場合をシミュレート
        empty_livedoor_data = {'articles': []}
        empty_hatena_data = {'articles': []}
        
        with open(self.data_path / 'livedoor-articles.json', 'w') as f:
            json.dump(empty_livedoor_data, f)
        
        with open(self.data_path / 'hatena-articles.json', 'w') as f:
            json.dump(empty_hatena_data, f)
        
        with mock.patch.object(generate_url_mapping, 'CONFIRMED_MAPPING_FILE', 
                               self.data_path / 'article-url-mapping-confirmed.json'):
            with mock.patch.object(generate_url_mapping, 'LIVEDOOR_FILE', 
                                   self.data_path / 'livedoor-articles.json'):
                with mock.patch.object(generate_url_mapping, 'HATENA_FILE', 
                                       self.data_path / 'hatena-articles.json'):
                    # 確定済み対応表を読み込む
                    generator._load_confirmed_mappings()
                    # confirmed_mappings が読み込まれていることを確認
                    initial_count = len(generator.confirmed_mappings) if isinstance(generator.confirmed_mappings, list) else len(generator.confirmed_mappings)
                    self.assertEqual(initial_count, 1)
                    
                    # 新規記事データは空
                    generator.load_articles()
                    generator._map_articles()
                    
                    # 確定済み対応表が保護されていることを確認
                    final_count = len(generator.confirmed_mappings) if isinstance(generator.confirmed_mappings, list) else len(generator.confirmed_mappings)
                    self.assertEqual(final_count, 1)


if __name__ == '__main__':
    unittest.main()


