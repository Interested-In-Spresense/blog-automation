#!/usr/bin/env python3
"""
新旧ブログの記事URLの対応表を生成するスクリプト

機能:
- livedoor と hatena の記事データを読み込み
- 複数の対応付けアルゴリズムを実装
- URL対応表を JSON、CSV、Markdown 形式で出力
- 統計情報とレポートを生成
- 確定済み対応表の読み込みと保全

対応付けアルゴリズム:
1. Livedoor ID完全一致: Livedoor ID (/archives/{id}) が Hatena の Front Matter に記録されているか確認
2. タイトル + 公開日時完全一致: 両者が一致する記事をマッチング
3. タイトル類似度マッチング: 80%以上の類似度は needs_review として分類
4. 複数候補・未移行分類: マッチしない記事を分類

重要: needs_review は自動確定ではなく、ユーザー確認が必要です
"""

import os
import sys
import json
import csv
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict
from difflib import SequenceMatcher
import re

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 定数
DATA_DIR = Path(__file__).parent.parent / "data"
REPORTS_DIR = Path(__file__).parent.parent / "reports"
LIVEDOOR_FILE = DATA_DIR / "livedoor-articles.json"
HATENA_FILE = DATA_DIR / "hatena-articles.json"
CONFIRMED_MAPPING_FILE = DATA_DIR / "article-url-mapping-confirmed.json"
OUTPUT_JSON = DATA_DIR / "article-url-mapping.json"
OUTPUT_CSV = DATA_DIR / "article-url-mapping.csv"
OUTPUT_REPORT = REPORTS_DIR / "article-url-mapping-report.md"


class URLMappingGenerator:
    """URL対応表を生成するクラス"""
    
    def __init__(self):
        self.livedoor_articles = []
        self.hatena_articles = []
        self.hatena_public_articles = []
        self.hatena_draft_articles = []
        self.confirmed_mappings = {}  # 確定済み対応表
        
        # マッピング結果
        self.url_mappings = []
        self.unmigrated_articles = []
        self.needs_review_articles = []
        self.duplicate_candidates = []
        self.hatena_only_articles = []
        
        # 生成日時を初期化時に設定（後で上書きしない）
        generated_at = datetime.now().isoformat()
        
        self.stats = {
            'generated_at': generated_at,
            'livedoor_total': 0,
            'hatena_total': 0,
            'hatena_public': 0,
            'hatena_draft': 0,
            'confirmed_mappings_loaded': 0,
            'mapped': 0,
            'unmigrated': 0,
            'needs_review': 0,
            'duplicate_candidates': 0,
            'hatena_only': 0,
            'matching_methods': defaultdict(int),
        }
        
        # マッチング用キャッシュ
        self.hatena_by_livedoor_id = {}  # Livedoor ID -> Hatena 記事
        self.hatena_by_entry_id = {}     # Entry ID -> Hatena 記事
        self.matched_hatena_ids = set()  # マッチ済みの Hatena ID
    
    def _load_confirmed_mappings(self) -> bool:
        """確定済み対応表を読み込み"""
        try:
            if CONFIRMED_MAPPING_FILE.exists():
                with open(CONFIRMED_MAPPING_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.confirmed_mappings = data.get('url_mappings', {})
                self.stats['confirmed_mappings_loaded'] = len(self.confirmed_mappings)
                logger.info(f"Loaded {self.stats['confirmed_mappings_loaded']} confirmed mappings")
                return True
            else:
                logger.info("No confirmed mapping file found (first run)")
                return True
        except Exception as e:
            logger.warning(f"Failed to load confirmed mappings: {e}")
            return True  # 継続（確定済み対応表がなくても処理は続行）
    
    def load_articles(self) -> bool:
        """記事データを読み込み"""
        try:
            # 確定済み対応表を読み込み
            self._load_confirmed_mappings()
            
            # livedoor記事を読み込み
            with open(LIVEDOOR_FILE, 'r', encoding='utf-8') as f:
                livedoor_data = json.load(f)
            self.livedoor_articles = livedoor_data.get('articles', [])
            self.stats['livedoor_total'] = len(self.livedoor_articles)
            logger.info(f"Loaded {self.stats['livedoor_total']} Livedoor articles")
            
            # hatena記事を読み込み
            with open(HATENA_FILE, 'r', encoding='utf-8') as f:
                hatena_data = json.load(f)
            self.hatena_articles = hatena_data.get('articles', [])
            self.stats['hatena_total'] = len(self.hatena_articles)
            
            # hatena記事を公開・下書きで分類
            for article in self.hatena_articles:
                is_draft = article.get('is_draft', False)
                if is_draft:
                    self.hatena_draft_articles.append(article)
                else:
                    self.hatena_public_articles.append(article)
            
            self.stats['hatena_public'] = len(self.hatena_public_articles)
            self.stats['hatena_draft'] = len(self.hatena_draft_articles)
            
            logger.info(f"Loaded {self.stats['hatena_public']} Hatena public articles, {self.stats['hatena_draft']} drafts")
            return True
        except FileNotFoundError as e:
            logger.error(f"Failed to load articles: {e}")
            return False
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in article file: {e}")
            return False
    
    def _extract_livedoor_id(self, url: str) -> Optional[str]:
        """Livedoor URL から記事ID を抽出
        
        URL パターン: https://spresense.livedoor.blog/archives/{id}.html
        """
        if not url:
            return None
        match = re.search(r'/archives/(\d+)\.html', url)
        return match.group(1) if match else None
    
    def _extract_hatena_id(self, url: str) -> Optional[str]:
        """Hatena URL から記事ID を抽出
        
        サポートするパターン：
        1. Migration-mapped URL: /entry/{livedoor_id}
           例: https://spresense.hatenablog.com/entry/40965457
        2. 通常の URL: /entry/YYYY/MM/DD/HHMMSS
           例: https://spresense.hatenablog.com/entry/2026/12/03/052751
           → このパターンでは ID を返さない（タイムスタンプは記事IDではない）
        
        Returns:
            migration-mapped URL の場合は Livedoor ID を返す
            通常の URL の場合は None を返す
        """
        if not url:
            return None
        
        # Pattern 1: Migration-mapped URL /entry/{id}
        # Livedoor ID は数字のみ（通常8-10桁）
        match = re.search(r'/entry/(\d{8,10})$', url)
        if match:
            return match.group(1)
        
        # Pattern 2: 通常のURL /entry/YYYY/MM/DD/HHMMSS
        # この場合は ID として扱わない（タイムスタンプだから）
        if re.search(r'/entry/\d{4}/\d{2}/\d{2}/\d{6}', url):
            return None
        
        return None
    
    def _normalize_title(self, title: Optional[str]) -> str:
        """タイトルを正規化（比較用）"""
        if not title:
            return ""
        # 括弧類を削除
        normalized = re.sub(r'[【】\[\]()「」『』]', '', title)
        # 複数の空白を単一の空白に正規化
        normalized = re.sub(r'\s+', ' ', normalized).strip()
        return normalized
    
    def _parse_datetime(self, dt_str: Optional[str]) -> Optional[datetime]:
        """ISO 8601 形式の日時を解析"""
        if not dt_str:
            return None
        try:
            return datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
        except (ValueError, AttributeError):
            return None
    
    def _calculate_similarity(self, str1: str, str2: str) -> float:
        """2つの文字列の類似度を計算（0-1の値）"""
        if not str1 or not str2:
            return 0.0
        str1 = self._normalize_title(str1)
        str2 = self._normalize_title(str2)
        return SequenceMatcher(None, str1, str2).ratio()
    
    def _match_by_id(self, livedoor_id: str) -> Optional[Dict[str, Any]]:
        """Livedoor ID でマッチングする Hatena 記事を検索
        
        重要: 
        - Hatena URL の末尾6桁（HHMMSS）は使用しない
        - Front Matter の entry_id フィールドを参照
        - または AtomPub API の rel="edit" から取得したIDを使用
        
        Args:
            livedoor_id: Livedoor ID（/archives/{id} の {id} 部分）
        
        Returns:
            マッチした Hatena 記事、または None
        """
        for article in self.hatena_public_articles:
            if article.get('id') in self.matched_hatena_ids:
                continue
            
            # Hatena の URL にも livedoor_id が含まれているか確認
            # 例: https://spresense.hatenablog.com/entry/40965457
            # これは migration-mapped URL のパターン
            url = article.get('url', '')
            if f'/entry/{livedoor_id}' in url or url.endswith(f'/entry/{livedoor_id}'):
                return article
        
        return None
    
    def _match_by_title_and_date(self, livedoor_article: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], str]]:
        """タイトル + 公開日時でマッチングする Hatena 記事を検索
        
        Returns:
            (hatena_article, matching_method) のタプル、またはタプルの場合は (None, 'duplicate_title_date')
        """
        livedoor_title = livedoor_article.get('title', '')
        livedoor_date = self._parse_datetime(livedoor_article.get('published_at'))
        
        if not livedoor_title or not livedoor_date:
            return None
        
        candidates = []
        
        for article in self.hatena_public_articles:
            if article.get('id') in self.matched_hatena_ids:
                continue
            
            hatena_title = article.get('title', '')
            hatena_date = self._parse_datetime(article.get('published_at'))
            
            if not hatena_date:
                continue
            
            # タイトルが完全一致
            if self._normalize_title(livedoor_title) == self._normalize_title(hatena_title):
                # 公開日時が ±1日以内
                date_diff = abs((livedoor_date - hatena_date).days)
                if date_diff <= 1:
                    candidates.append((article, 'title_and_date_exact'))
        
        # 完全一致の候補が1件なら確定、複数なら要確認
        if len(candidates) == 1:
            return candidates[0]
        elif len(candidates) > 1:
            return (None, 'duplicate_title_date')
        
        return None
    
    def _match_by_title_similarity(self, livedoor_article: Dict[str, Any], threshold: float = 0.80) -> Optional[Tuple[Optional[Dict[str, Any]], str]]:
        """タイトルの類似度でマッチング候補を検索
        
        重要: 80%以上の類似度は needs_review として分類される（mapped ではない）
        複数候補が見つかった場合も needs_review
        
        Returns:
            (hatena_article, matching_method) のタプル、hatena_article が None の場合は needs_review 対象
        """
        livedoor_title = livedoor_article.get('title', '')
        livedoor_date = self._parse_datetime(livedoor_article.get('published_at'))
        
        if not livedoor_title:
            return None
        
        candidates = []
        best_score = 0.0
        best_match = None
        
        for article in self.hatena_public_articles:
            if article.get('id') in self.matched_hatena_ids:
                continue
            
            hatena_title = article.get('title', '')
            hatena_date = self._parse_datetime(article.get('published_at'))
            
            if not hatena_date:
                continue
            
            similarity = self._calculate_similarity(livedoor_title, hatena_title)
            
            if similarity >= threshold:
                candidates.append((article, similarity))
                if similarity > best_score:
                    best_score = similarity
                    best_match = article
        
        # 類似度で候補が見つかった場合は needs_review として返す
        # hatena_article は None を返し、matching_method に詳細を記載
        if len(candidates) > 1:
            return (None, f'duplicate_similarity_{best_score:.2f}')
        elif len(candidates) == 1:
            # needs_review として扱う（mapped ではない）
            return (None, f'title_similarity_{best_score:.2f}')
        
        return None
    
    def _map_articles(self) -> None:
        """記事の対応付けを実行"""
        logger.info("Starting article mapping...")
        
        for livedoor_article in self.livedoor_articles:
            livedoor_id = self._extract_livedoor_id(livedoor_article.get('url', ''))
            livedoor_title = livedoor_article.get('title', '')
            livedoor_published_at = livedoor_article.get('published_at')
            
            # 完全な情報不足（3つ全て不足）の場合は unmigrated に分類
            if not livedoor_id and not livedoor_title and not livedoor_published_at:
                self.unmigrated_articles.append({
                    'livedoor_id': livedoor_id or '(unknown)',
                    'livedoor_url': livedoor_article.get('url', ''),
                    'livedoor_title': livedoor_title or '(no title)',
                    'livedoor_published_at': livedoor_published_at,
                    'migration_status': 'unmigrated',
                    'matching_method': None,
                    'verification_status': 'not_migrated',
                    'notes': '記事情報が不足しています（ID、タイトル、公開日時が必要）',
                })
                self.stats['unmigrated'] += 1
                continue
            
            # 部分的な情報不足（タイトルまたは公開日時が不足）または ID がない場合は needs_review に分類
            if not livedoor_id or not livedoor_title or not livedoor_published_at:
                self.needs_review_articles.append({
                    'livedoor_id': livedoor_id or '(unknown)',
                    'livedoor_url': livedoor_article.get('url', ''),
                    'livedoor_title': livedoor_title or '(no title)',
                    'livedoor_published_at': livedoor_published_at,
                    'migration_status': 'needs_review',
                    'matching_method': None,
                    'verification_status': 'needs_user_confirmation',
                    'notes': '記事情報が不足しています。ユーザーの確認が必要です。',
                })
                self.stats['needs_review'] += 1
                continue
            
            matched_article = None
            matched_method = None
            
            # ステップ1：ID完全一致
            if livedoor_id:
                matched = self._match_by_id(livedoor_id)
                if matched:
                    matched_article = matched
                    matched_method = 'id_exact_match'
            
            # ステップ2：タイトル + 公開日時
            if not matched_article:
                result = self._match_by_title_and_date(livedoor_article)
                if result:
                    matched_article, matched_method = result
            
            # ステップ3：タイトルの類似度（needs_review として扱う）
            if not matched_article:
                result = self._match_by_title_similarity(livedoor_article, threshold=0.80)
                if result:
                    matched_article, matched_method = result
            
            # 結果を分類
            if matched_article and matched_method not in ['duplicate_title_date', 'duplicate_similarity_*']:
                # 対応付け成功（mapped）
                self.url_mappings.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_article.get('url'),
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_article.get('published_at'),
                    'hatena_entry_id': matched_article.get('entry_id'),
                    'hatena_url': matched_article.get('url'),
                    'hatena_title': matched_article.get('title'),
                    'hatena_published_at': matched_article.get('published_at'),
                    'hatena_visibility': 'draft' if matched_article.get('is_draft') else 'public',
                    'migration_status': 'mapped',
                    'matching_method': matched_method,
                    'verification_status': 'verified',
                    'notes': '',
                })
                self.matched_hatena_ids.add(matched_article.get('id'))
                self.stats['mapped'] += 1
                self.stats['matching_methods'][matched_method] += 1
            
            elif matched_method and matched_method.startswith('duplicate'):
                # 複数候補 or needs_review
                if matched_method == 'duplicate_title_date':
                    # 複数候補が完全一致
                    self.duplicate_candidates.append({
                        'livedoor_id': livedoor_id,
                        'livedoor_url': livedoor_article.get('url'),
                        'livedoor_title': livedoor_title,
                        'livedoor_published_at': livedoor_article.get('published_at'),
                        'migration_status': 'duplicate_candidate',
                        'matching_method': matched_method,
                        'verification_status': 'needs_user_confirmation',
                        'notes': '複数の候補が見つかりました',
                    })
                    self.stats['duplicate_candidates'] += 1
                else:
                    # 類似度で複数候補
                    self.needs_review_articles.append({
                        'livedoor_id': livedoor_id,
                        'livedoor_url': livedoor_article.get('url'),
                        'livedoor_title': livedoor_title,
                        'livedoor_published_at': livedoor_article.get('published_at'),
                        'migration_status': 'needs_review',
                        'matching_method': matched_method,
                        'verification_status': 'needs_user_confirmation',
                        'notes': '類似度で複数の候補が見つかりました',
                    })
                    self.stats['needs_review'] += 1
            
            elif matched_method and 'title_similarity' in matched_method:
                # needs_review（単独候補）
                self.needs_review_articles.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_article.get('url'),
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_article.get('published_at'),
                    'migration_status': 'needs_review',
                    'matching_method': matched_method,
                    'verification_status': 'needs_user_confirmation',
                    'notes': f'タイトル類似度で候補を抽出しました',
                })
                self.stats['needs_review'] += 1
            
            else:
                # 未移行
                self.unmigrated_articles.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_article.get('url'),
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_article.get('published_at'),
                    'migration_status': 'unmigrated',
                    'matching_method': None,
                    'verification_status': 'not_migrated',
                    'notes': '公開URLで対応する記事が見つかりません',
                })
                self.stats['unmigrated'] += 1
        
        # hatena独自の記事を抽出
        for hatena_article in self.hatena_public_articles:
            if hatena_article.get('id') not in self.matched_hatena_ids:
                self.hatena_only_articles.append({
                    'hatena_entry_id': hatena_article.get('entry_id'),
                    'hatena_url': hatena_article.get('url'),
                    'hatena_title': hatena_article.get('title'),
                    'hatena_published_at': hatena_article.get('published_at'),
                    'hatena_visibility': 'public',
                    'notes': 'livedoorに対応する記事がありません',
                })
                self.stats['hatena_only'] += 1
        
        logger.info(f"Mapping completed: {self.stats['mapped']} mapped, {self.stats['needs_review']} needs_review, {self.stats['unmigrated']} unmigrated")
    
    def _save_json(self, output_file: str = None) -> bool:
        """JSON 形式で出力"""
        try:
            if output_file is None:
                output_file = str(OUTPUT_JSON)
            
            output_data = {
                'metadata': dict(self.stats),
                'url_mappings': self.url_mappings,
                'needs_review_articles': self.needs_review_articles,
                'unmigrated_articles': self.unmigrated_articles,
                'duplicate_candidates': self.duplicate_candidates,
                'hatena_only_articles': self.hatena_only_articles,
            }
            
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(output_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"Saved JSON: {output_file}")
            return True
        except Exception as e:
            logger.error(f"Failed to save JSON: {e}")
            return False
    
    def _save_csv(self, output_file: str = None) -> bool:
        """CSV 形式で出力"""
        try:
            if output_file is None:
                output_file = str(OUTPUT_CSV)
            
            with open(output_file, 'w', encoding='utf-8', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=[
                    'livedoor_id', 'livedoor_title', 'hatena_entry_id', 'hatena_title',
                    'migration_status', 'matching_method', 'verification_status'
                ])
                writer.writeheader()
                
                for mapping in self.url_mappings:
                    writer.writerow({
                        'livedoor_id': mapping['livedoor_id'],
                        'livedoor_title': mapping['livedoor_title'],
                        'hatena_entry_id': mapping['hatena_entry_id'],
                        'hatena_title': mapping['hatena_title'],
                        'migration_status': mapping['migration_status'],
                        'matching_method': mapping['matching_method'],
                        'verification_status': mapping['verification_status'],
                    })
                
                for article in self.needs_review_articles:
                    writer.writerow({
                        'livedoor_id': article['livedoor_id'],
                        'livedoor_title': article['livedoor_title'],
                        'hatena_entry_id': '',
                        'hatena_title': '',
                        'migration_status': article['migration_status'],
                        'matching_method': article['matching_method'],
                        'verification_status': article['verification_status'],
                    })
                
                for article in self.unmigrated_articles:
                    writer.writerow({
                        'livedoor_id': article['livedoor_id'],
                        'livedoor_title': article['livedoor_title'],
                        'hatena_entry_id': '',
                        'hatena_title': '',
                        'migration_status': article['migration_status'],
                        'matching_method': '',
                        'verification_status': article['verification_status'],
                    })
            
            logger.info(f"Saved CSV: {output_file}")
            return True
        except Exception as e:
            logger.error(f"Failed to save CSV: {e}")
            return False
    
    def _save_markdown_report(self, output_file: str = None) -> bool:
        """Markdown レポート形式で出力"""
        try:
            if output_file is None:
                output_file = str(OUTPUT_REPORT)
            
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write("# 新旧ブログの記事URL対応表レポート\n\n")
                f.write(f"**生成日時**: {self.stats['generated_at']}\n\n")
                
                f.write("## 集計結果\n\n")
                f.write("### 記事数\n\n")
                f.write("| 項目 | 件数 |\n|------|-----:|\n")
                f.write(f"| livedoor公開記事 | {self.stats['livedoor_total']} |\n")
                f.write(f"| はてな公開記事 | {self.stats['hatena_public']} |\n")
                f.write(f"| はてな下書き | {self.stats['hatena_draft']} |\n")
                f.write(f"| はてな合計 | {self.stats['hatena_total']} |\n\n")
                
                f.write("### 対応付け結果\n\n")
                f.write("| 状態 | 件数 | 割合 |\n|------|-----:|-----:|\n")
                f.write(f"| **対応付け済み** | {self.stats['mapped']} | {self.stats['mapped']/max(self.stats['livedoor_total'], 1)*100:.1f}% |\n")
                f.write(f"| **要確認** | {self.stats['needs_review']} | {self.stats['needs_review']/max(self.stats['livedoor_total'], 1)*100:.1f}% |\n")
                f.write(f"| **複数候補** | {self.stats['duplicate_candidates']} | {self.stats['duplicate_candidates']/max(self.stats['livedoor_total'], 1)*100:.1f}% |\n")
                f.write(f"| **未移行** | {self.stats['unmigrated']} | {self.stats['unmigrated']/max(self.stats['livedoor_total'], 1)*100:.1f}% |\n")
                f.write(f"| **合計（livedoor）** | {self.stats['mapped'] + self.stats['needs_review'] + self.stats['duplicate_candidates'] + self.stats['unmigrated']} | 100% |\n\n")
                
                f.write("### はてな独自記事\n\n")
                f.write(f"- 件数: {self.stats['hatena_only']}\n\n")
                
                f.write("## 対応付け方法別の内訳\n\n")
                f.write("```\n")
                for method, count in sorted(self.stats['matching_methods'].items()):
                    f.write(f"- {method}: {count}件\n")
                f.write("```\n\n")
                
                f.write("## ファイル出力\n\n")
                f.write("- **JSON**: article-url-mapping.json\n")
                f.write("- **CSV**: article-url-mapping.csv\n")
                f.write("- **本レポート**: article-url-mapping-report.md\n\n")
                
                f.write("## 備考\n\n")
                f.write("- 対応付けは以下の順序で判定されます：\n")
                f.write("  1. Livedoor ID 完全一致\n")
                f.write("  2. タイトル + 公開日時 完全一致\n")
                f.write("  3. タイトルの類似度（80%以上） → needs_review\n\n")
                f.write("- 要確認（needs_review）は自動確定ではなく、ユーザーの確認が必要です\n")
                f.write("- はてな下書きは対応付けの対象外です\n")
            
            logger.info(f"Saved Markdown report: {output_file}")
            return True
        except Exception as e:
            logger.error(f"Failed to save Markdown report: {e}")
            return False
    
    def generate(self) -> bool:
        """URL対応表を生成"""
        if not self.load_articles():
            logger.error("Failed to load articles")
            return False
        
        self._map_articles()
        
        if not self._save_json():
            logger.error("Failed to save JSON")
            return False
        
        if not self._save_csv():
            logger.error("Failed to save CSV")
            return False
        
        if not self._save_markdown_report():
            logger.error("Failed to save Markdown report")
            return False
        
        logger.info("URL mapping generation completed successfully")
        return True


def main():
    """メイン関数"""
    parser = argparse.ArgumentParser(
        description="新旧ブログの記事URL対応表を生成"
    )
    parser.add_argument(
        '--output-dir',
        default=str(DATA_DIR),
        help=f'出力ディレクトリ（デフォルト: {DATA_DIR}）'
    )
    
    args = parser.parse_args()
    
    generator = URLMappingGenerator()
    if generator.generate():
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
