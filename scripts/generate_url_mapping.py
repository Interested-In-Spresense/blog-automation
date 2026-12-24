#!/usr/bin/env python3
"""
新旧ブログの記事URLの対応表を生成するスクリプト（修正版）

機能:
- Livedoor と Hatena の記事データを読み込み
- URL ベースの記事ID照合を最優先で実施
- ID 完全一致時はメタデータ不足でも対応付けを成立させる
- 枝番付きURL (_1) も候補として検出
- URL対応表を JSON、CSV、Markdown 形式で出力

対応付けアルゴリズム（優先度順）:
1. Livedoor ID完全一致: /archives/{id}.html ↔ /entry/{id}
2. 枝番付き候補: /archives/{id}.html ↔ /entry/{id}_N
3. タイトル + 公開日時完全一致
4. タイトル類似度マッチング: 80%以上の類似度は needs_review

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
        
        # 生成日時を初期化時に設定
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
        self.hatena_by_livedoor_id = {}  # Livedoor ID -> Hatena 記事リスト
        self.matched_hatena_ids = set()  # マッチ済みの Hatena ID

    def _extract_livedoor_id(self, url: str) -> Optional[str]:
        """Livedoor URL から記事 ID を抽出
        
        URL パターン: https://spresense.livedoor.blog/archives/{id}.html
        """
        if not url:
            return None
        match = re.search(r'/archives/(\d+)\.html', url)
        return match.group(1) if match else None

    def _extract_hatena_id_exact(self, url: str) -> Optional[str]:
        """Hatena URL から正確な記事 ID を抽出（枝番を含む）
        
        URL パターン:
        1. Migration-mapped URL: /entry/{livedoor_id}
        2. Migration-mapped URL with suffix: /entry/{livedoor_id}_1
        3. 通常の Hatena URL: /entry/YYYY/MM/DD/HHMMSS （マッチしない）
        
        Returns:
            ID（枝番あり） または None
        """
        if not url:
            return None
        
        # Pattern 1,2: Migration-mapped URL /entry/{id} または /entry/{id}_N
        # 6～10桁の ID（Livedoor ID と同じ）、オプションで枝番付き
        match = re.search(r'/entry/(\d{6,10}(?:_\d+)?)', url)
        if match:
            return match.group(1)
        
        return None

    def _extract_hatena_id_base(self, url: str) -> Optional[str]:
        """Hatena URL から基本記事 ID を抽出（枝番なし）
        
        Migration-mapped URL の場合は Livedoor ID を返す
        """
        if not url:
            return None
        
        # Pattern: /entry/{id} または /entry/{id}_N → {id} を返す
        match = re.search(r'/entry/(\d{6,10})(?:_\d+)?', url)
        if match:
            return match.group(1)
        
        return None

    def _build_hatena_index(self):
        """Hatena 記事を Livedoor ID でインデックス化"""
        self.hatena_by_livedoor_id = defaultdict(list)
        
        for article in self.hatena_public_articles:
            url = article.get('url', '')
            
            # 基本 ID を抽出
            base_id = self._extract_hatena_id_base(url)
            if base_id:
                self.hatena_by_livedoor_id[base_id].append(article)

    def _normalize_title(self, title: Optional[str]) -> str:
        """タイトルを正規化（比較用）"""
        if not title:
            return ""
        # 括弧類を削除
        normalized = re.sub(r'[【】\[\]()「」『』]', '', title)
        # 複数の空白を単一の空白に正規化
        normalized = re.sub(r'\s+', ' ', normalized).strip()
        return normalized.lower()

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

    def _match_by_id(self, livedoor_id: str) -> Optional[Tuple[Dict[str, Any], str]]:
        """
        Livedoor ID でマッチングする Hatena 記事を検索
        
        Returns:
            (hatena_article, matching_method) のタプル、または None
        """
        candidates = self.hatena_by_livedoor_id.get(livedoor_id, [])
        
        # 既にマッチ済みの候補を除外（URL で判定）
        available = [a for a in candidates if a.get('url') not in self.matched_hatena_ids]
        
        if not available:
            return None
        
        # 枝番なしと枝番付きを分離
        suffix_versions = [a for a in available if '_' in a.get('url', '')]
        non_suffix_versions = [a for a in available if '_' not in a.get('url', '')]
        
        # 優先順位1: 枝番なしの単独候補 → id_exact_match
        if len(non_suffix_versions) == 1 and not suffix_versions:
            return non_suffix_versions[0], 'id_exact_match'
        
        # 優先順位2: 枝番付きのみ（単独 or 複数） → 枝番付き候補として処理（別途検出）
        # ※ ここでは None を返して、ステップ 2.5 で検出させる
        if suffix_versions and not non_suffix_versions:
            return None
        
        # その他のケース（枝番なし複数、両方混在など） → エラー判定
        return None

    def _match_by_id_with_suffix(self, livedoor_id: str) -> Optional[Tuple[Dict[str, Any], str]]:
        """
        枝番付きURL (/entry/{id}_N) の候補を検出
        
        Returns:
            (hatena_article, matching_method) のタプル、または None
        """
        # hatena_by_livedoor_id から枝番付きの候補を探す
        candidates = self.hatena_by_livedoor_id.get(livedoor_id, [])
        
        # 枝番付きの候補のみフィルタ（すでにマッチ済みを除外）
        suffix_candidates = [
            a for a in candidates
            if '_' in a.get('url', '') and a.get('url') not in self.matched_hatena_ids
        ]
        
        if len(suffix_candidates) == 1:
            return suffix_candidates[0], 'id_with_suffix_candidate'
        elif len(suffix_candidates) > 1:
            # 複数の枝番付き候補→エラー
            return None, 'duplicate_id_with_suffix'
        
        return None

    def _match_by_title_and_date(self, livedoor_article: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], str]]:
        """タイトル + 公開日時でマッチングする Hatena 記事を検索
        
        Returns:
            (hatena_article, matching_method) のタプル、または None
        """
        livedoor_title = self._normalize_title(livedoor_article.get('title', ''))
        livedoor_date = self._parse_datetime(livedoor_article.get('published_at'))
        
        if not livedoor_title or not livedoor_date:
            return None
        
        matches = []
        for article in self.hatena_public_articles:
            # URL で既マッチを判定（id フィールドが None だから）
            if article.get('url') in self.matched_hatena_ids:
                continue
            
            hatena_title = self._normalize_title(article.get('title', ''))
            hatena_date = self._parse_datetime(article.get('published_at'))
            
            if not hatena_title or not hatena_date:
                continue
            
            # タイトル完全一致
            if livedoor_title != hatena_title:
                continue
            
            # 公開日の差が1日以内
            day_diff = abs((livedoor_date.date() - hatena_date.date()).days)
            if day_diff <= 1:
                matches.append(article)
        
        if len(matches) == 1:
            return matches[0], 'title_date_exact'
        elif len(matches) > 1:
            return None, 'duplicate_title_date'
        
        return None

    def _match_by_title_similarity(self, livedoor_article: Dict[str, Any], threshold: float = 0.80) -> Optional[Tuple[Optional[Dict[str, Any]], str]]:
        """タイトル類似度マッチングする Hatena 記事を検索
        
        Returns:
            (hatena_article, matching_method) のタプル。複数候補時は (None, 'duplicate_similarity_*')
        """
        livedoor_title = livedoor_article.get('title', '')
        if not livedoor_title:
            return None
        
        matches = []
        for article in self.hatena_public_articles:
            # URL で既マッチを判定（id フィールドが None だから）
            if article.get('url') in self.matched_hatena_ids:
                continue
            
            hatena_title = article.get('title', '')
            if not hatena_title:
                continue
            
            similarity = self._calculate_similarity(livedoor_title, hatena_title)
            if similarity >= threshold:
                matches.append((article, similarity))
        
        if len(matches) == 1:
            return matches[0][0], f'title_similarity_{int(matches[0][1] * 100)}'
        elif len(matches) > 1:
            # 複数候補：類似度でマッチ
            return None, f'duplicate_similarity_top_{int(matches[0][1] * 100)}'
        
        return None

    def _map_articles(self) -> bool:
        """記事をマッピング"""
        logger.info("Starting article mapping...")
        for livedoor_article in self.livedoor_articles:
            livedoor_id = self._extract_livedoor_id(livedoor_article.get('url', ''))
            livedoor_url = livedoor_article.get('url', '')
            livedoor_title = livedoor_article.get('title', '')
            livedoor_published_at = livedoor_article.get('published_at')
            
            matched_article = None
            matched_method = None
            
            # ステップ1：Livedoor ID で完全一致
            if livedoor_id:
                result = self._match_by_id(livedoor_id)
                if result:
                    matched_article, matched_method = result
            
            # ステップ2：Livedoor ID で枝番付き候補（ステップ1で見つからない場合のみ）
            suffix_candidate = None
            suffix_method = None
            if not matched_article and livedoor_id:
                result = self._match_by_id_with_suffix(livedoor_id)
                if result:
                    matched_article, matched_method = result
            elif matched_article and matched_method == 'id_exact_match' and livedoor_id:
                # ステップ1で枝番なし版が見つかった場合、枝番付き版も確認
                result = self._match_by_id_with_suffix(livedoor_id)
                if result:
                    suffix_candidate, suffix_method = result
            
            # ステップ3：タイトル + 公開日時で完全一致
            if not matched_article:
                result = self._match_by_title_and_date(livedoor_article)
                if result:
                    matched_article, matched_method = result
            
            # ステップ4：タイトル類似度マッチング
            if not matched_article:
                result = self._match_by_title_similarity(livedoor_article, threshold=0.80)
                if result:
                    matched_article, matched_method = result
            
            # 結果を分類
            if matched_method == 'id_exact_match':
                # ✅ ID完全一致：対応付け成功（タイトル不足でも OK）
                self.url_mappings.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_url,
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_published_at,
                    'hatena_article_id': matched_article.get('article_id'),  # article_id を使用
                    'hatena_url': matched_article.get('url'),
                    'hatena_title': matched_article.get('title'),
                    'hatena_published_at': matched_article.get('published_at'),
                    'hatena_visibility': 'draft' if matched_article.get('is_draft') else 'public',
                    'migration_status': 'mapped',
                    'matching_method': matched_method,
                    'verification_status': 'verified',
                    'notes': '',
                })
                self.matched_hatena_ids.add(matched_article.get('url'))
                self.stats['mapped'] += 1
                self.stats['matching_methods'][matched_method] += 1
                
                # 枝番付き版も記録（needs_review）
                if suffix_candidate and suffix_method == 'id_with_suffix_candidate':
                    self.needs_review_articles.append({
                        'livedoor_id': livedoor_id,
                        'livedoor_url': livedoor_url,
                        'livedoor_title': livedoor_title,
                        'livedoor_published_at': livedoor_published_at,
                        'hatena_url': suffix_candidate.get('url'),
                        'migration_status': 'needs_review',
                        'matching_method': suffix_method,
                        'verification_status': 'needs_user_confirmation',
                        'notes': f'枝番付きURL (/entry/{livedoor_id}_N) の候補を検出: {suffix_candidate.get("url")}',
                    })
                    self.matched_hatena_ids.add(suffix_candidate.get('url'))
                    self.stats['needs_review'] += 1
                    self.stats['matching_methods'][suffix_method] += 1
            
            elif matched_method == 'id_with_suffix_candidate':
                # 枝番付きURL候補：needs_review
                self.needs_review_articles.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_url,
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_published_at,
                    'hatena_url': matched_article.get('url'),
                    'migration_status': 'needs_review',
                    'matching_method': matched_method,
                    'verification_status': 'needs_user_confirmation',
                    'notes': f'枝番付きURL (/entry/{livedoor_id}_N) の候補を検出: {matched_article.get("url")}',
                })
                self.matched_hatena_ids.add(matched_article.get('url'))
                self.stats['needs_review'] += 1
                self.stats['matching_methods'][matched_method] += 1
            
            elif matched_method in ['title_date_exact', 'title_similarity_*']:
                # タイトル・日時 or 類似度マッチ（単独候補）：mapped
                self.url_mappings.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_url,
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_published_at,
                    'hatena_article_id': matched_article.get('article_id'),
                    'hatena_url': matched_article.get('url'),
                    'hatena_title': matched_article.get('title'),
                    'hatena_published_at': matched_article.get('published_at'),
                    'hatena_visibility': 'draft' if matched_article.get('is_draft') else 'public',
                    'migration_status': 'mapped',
                    'matching_method': matched_method,
                    'verification_status': 'verified',
                    'notes': '',
                })
                self.matched_hatena_ids.add(matched_article.get('url'))
                self.stats['mapped'] += 1
                self.stats['matching_methods'][matched_method] += 1
            
            elif matched_method and matched_method.startswith('duplicate'):
                # 複数候補：needs_review
                self.needs_review_articles.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_url,
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_published_at,
                    'migration_status': 'needs_review',
                    'matching_method': matched_method,
                    'verification_status': 'needs_user_confirmation',
                    'notes': f'{matched_method}: 複数の候補が見つかりました',
                })
                self.stats['needs_review'] += 1
                self.stats['matching_methods'][matched_method] += 1
            
            else:
                # 未移行
                self.unmigrated_articles.append({
                    'livedoor_id': livedoor_id,
                    'livedoor_url': livedoor_url,
                    'livedoor_title': livedoor_title,
                    'livedoor_published_at': livedoor_published_at,
                    'migration_status': 'unmigrated',
                    'matching_method': None,
                    'verification_status': 'not_migrated',
                    'notes': '公開URLで対応する記事が見つかりません',
                })
                self.stats['unmigrated'] += 1
        
        # Hatena独自の記事を抽出
        for hatena_article in self.hatena_public_articles:
            if hatena_article.get('url') not in self.matched_hatena_ids:
                self.hatena_only_articles.append({
                    'hatena_article_id': hatena_article.get('article_id'),
                    'hatena_url': hatena_article.get('url'),
                    'hatena_title': hatena_article.get('title'),
                    'hatena_published_at': hatena_article.get('published_at'),
                    'hatena_visibility': 'public',
                    'notes': 'Livedoorに対応する記事がありません',
                })
                self.stats['hatena_only'] += 1
        
        return True

    def _load_articles(self) -> bool:
        """記事データを読み込み"""
        try:
            with open(LIVEDOOR_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.livedoor_articles = data.get('articles', [])
            self.stats['livedoor_total'] = len(self.livedoor_articles)
            logger.info(f"Loaded {self.stats['livedoor_total']} Livedoor articles")
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.error(f"Error loading Livedoor articles: {e}")
            return False
        
        try:
            with open(HATENA_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.hatena_articles = data.get('articles', [])
            self.hatena_public_articles = [a for a in self.hatena_articles if not a.get('is_draft')]
            self.hatena_draft_articles = [a for a in self.hatena_articles if a.get('is_draft')]
            self.stats['hatena_total'] = len(self.hatena_articles)
            self.stats['hatena_public'] = len(self.hatena_public_articles)
            self.stats['hatena_draft'] = len(self.hatena_draft_articles)
            logger.info(f"Loaded {self.stats['hatena_total']} Hatena articles ({self.stats['hatena_public']} public, {self.stats['hatena_draft']} draft)")
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.error(f"Error loading Hatena articles: {e}")
            return False
        
        return True

    def _write_json(self) -> bool:
        """JSON 形式で出力"""
        output_data = {
            'metadata': self.stats,
            'url_mappings': self.url_mappings,
            'needs_review': self.needs_review_articles,
            'unmigrated': self.unmigrated_articles,
            'hatena_only': self.hatena_only_articles,
        }
        
        try:
            OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
            with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
                json.dump(output_data, f, ensure_ascii=False, indent=2)
            logger.info(f"Wrote JSON output: {OUTPUT_JSON}")
            return True
        except IOError as e:
            logger.error(f"Error writing JSON: {e}")
            return False

    def _write_csv(self) -> bool:
        """CSV 形式で出力"""
        try:
            OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
            with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as f:
                # mapped + needs_review を合わせて出力
                all_mappings = self.url_mappings + self.needs_review_articles
                
                if not all_mappings:
                    logger.warning("No mappings to write")
                    return True
                
                fieldnames = [
                    'livedoor_id', 'livedoor_url', 'livedoor_title', 'livedoor_published_at',
                    'hatena_article_id', 'hatena_url', 'hatena_title', 'hatena_published_at',
                    'hatena_visibility', 'migration_status', 'matching_method', 'verification_status', 'notes'
                ]
                
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                writer.writeheader()
                writer.writerows(all_mappings)
            
            logger.info(f"Wrote CSV output: {OUTPUT_CSV}")
            return True
        except IOError as e:
            logger.error(f"Error writing CSV: {e}")
            return False

    def _write_report(self) -> bool:
        """Markdown レポートを出力"""
        try:
            REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            
            with open(OUTPUT_REPORT, 'w', encoding='utf-8') as f:
                f.write("# URL対応表生成レポート\n\n")
                f.write(f"**生成日時**: {self.stats['generated_at']}\n\n")
                
                f.write("## 統計情報\n\n")
                f.write(f"| 項目 | 件数 |\n")
                f.write(f"|------|------|\n")
                f.write(f"| Livedoor記事 | {self.stats['livedoor_total']} |\n")
                f.write(f"| Hatena記事（公開） | {self.stats['hatena_public']} |\n")
                f.write(f"| Hatena記事（下書き） | {self.stats['hatena_draft']} |\n")
                f.write(f"| **対応付け成功（mapped）** | {self.stats['mapped']} |\n")
                f.write(f"| **要確認（needs_review）** | {self.stats['needs_review']} |\n")
                f.write(f"| **未移行（unmigrated）** | {self.stats['unmigrated']} |\n")
                f.write(f"| **Hatena独自記事** | {self.stats['hatena_only']} |\n\n")
                
                if self.stats['livedoor_total'] > 0:
                    migration_rate = (self.stats['mapped'] / self.stats['livedoor_total']) * 100
                    f.write(f"**移行率**: {self.stats['mapped']}/{self.stats['livedoor_total']} = {migration_rate:.1f}%\n\n")
                
                f.write("## マッチング方法別集計\n\n")
                for method, count in sorted(self.stats['matching_methods'].items(), key=lambda x: x[1], reverse=True):
                    f.write(f"- {method}: {count}\n")
                
                f.write("\n")
            
            logger.info(f"Wrote Markdown report: {OUTPUT_REPORT}")
            return True
        except IOError as e:
            logger.error(f"Error writing report: {e}")
            return False

    def run(self) -> bool:
        """実行"""
        if not self._load_articles():
            return False
        
        self._build_hatena_index()
        
        if not self._map_articles():
            return False
        
        if not self._write_json() or not self._write_csv() or not self._write_report():
            return False
        
        logger.info("URL mapping generation completed successfully")
        return True


def main():
    parser = argparse.ArgumentParser(description='Generate URL mapping between Livedoor and Hatena blogs')
    args = parser.parse_args()
    
    generator = URLMappingGenerator()
    success = generator.run()
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
