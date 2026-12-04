#!/usr/bin/env python3
"""
Livedoor と Hatena のブログ記事を比較するスクリプト

機能:
1. JSON 読み込み（livedoor, hatena）
2. 記事メタデータの正規化
3. 照合処理（複数のマッチングパターン）
4. 差異検出（要確認判定）
5. 記事の分類（移行済み、未移行、新規、要確認）
6. CSV レポート生成
7. Markdown レポート生成
"""

import os
import sys
import json
import logging
import argparse
import csv
import re
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from collections import defaultdict

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 定数
DATA_DIR = Path(__file__).parent.parent / "data"
LIVEDOOR_FILE = DATA_DIR / "livedoor-articles.json"
HATENA_FILE = DATA_DIR / "hatena-articles.json"
OUTPUT_CSV = DATA_DIR / "article-comparison.csv"
REPORTS_DIR = Path(__file__).parent.parent / "reports"
OUTPUT_MD = REPORTS_DIR / "blog-comparison.md"


class ArticleComparator:
    """ブログ記事の比較を行うクラス"""

    def __init__(self):
        self.livedoor_articles = []
        self.hatena_articles = []
        self.comparison_results = []
        self.stats = {
            'total_livedoor': 0,
            'total_hatena': 0,
            'hatena_published': 0,
            'hatena_draft': 0,
            'matched': 0,
            'url_matched': 0,
            'title_date_matched': 0,
            'unmatched_livedoor': 0,
            'new_hatena': 0,
            'needs_review': 0,
            'by_month': {},
        }
        self.livedoor_by_month = defaultdict(int)
        self.matched_livedoor_ids = set()
        self.matched_hatena_ids = set()

    def load_livedoor_articles(self, file_path: Path = LIVEDOOR_FILE) -> bool:
        """Livedoor 記事 JSON を読み込み"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            self.livedoor_articles = data.get('articles', [])
            self.stats['total_livedoor'] = len(self.livedoor_articles)
            
            logger.info(f"Loaded {self.stats['total_livedoor']} Livedoor articles")
            
            # 月別統計
            for article in self.livedoor_articles:
                if article.get('published_at'):
                    month = article['published_at'][:7]  # YYYY-MM
                    self.livedoor_by_month[month] += 1
            
            return True
        except FileNotFoundError:
            logger.error(f"File not found: {file_path}")
            return False
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in {file_path}: {e}")
            return False

    def load_hatena_articles(self, file_path: Path = HATENA_FILE) -> bool:
        """Hatena 記事 JSON を読み込み"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            self.hatena_articles = data.get('articles', [])
            self.stats['total_hatena'] = len(self.hatena_articles)
            
            # 下書き・公開の集計
            for article in self.hatena_articles:
                if article.get('is_draft'):
                    self.stats['hatena_draft'] += 1
                else:
                    self.stats['hatena_published'] += 1
            
            logger.info(f"Loaded {self.stats['total_hatena']} Hatena articles "
                       f"({self.stats['hatena_published']} published, "
                       f"{self.stats['hatena_draft']} draft)")
            
            return True
        except FileNotFoundError:
            logger.error(f"File not found: {file_path}")
            return False
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in {file_path}: {e}")
            return False

    def _extract_livedoor_id(self, url: str) -> Optional[str]:
        """Livedoor URL から記事 ID を抽出"""
        match = re.search(r'/archives/(\d+)\.html', url)
        return match.group(1) if match else None

    def _extract_hatena_id(self, url: str) -> Optional[str]:
        """Hatena URL から記事 ID を抽出"""
        match = re.search(r'/entry/(\d+)', url)
        return match.group(1) if match else None

    def _normalize_text(self, text: str) -> str:
        """テキストを正規化（比較用）"""
        return text.strip().lower()

    def _parse_datetime(self, dt_str: str) -> Optional[datetime]:
        """ISO 8601 形式の日時文字列をパース"""
        try:
            # ISO 8601 形式をサポート
            if 'T' in dt_str:
                # 'Z' または '+' より前の部分を取得
                dt_part = dt_str.split('+')[0].split('Z')[0]
                return datetime.fromisoformat(dt_part)
            else:
                return datetime.fromisoformat(dt_str)
        except (ValueError, AttributeError):
            return None

    def _match_by_url(self, livedoor_article: Dict, hatena_article: Dict) -> bool:
        """URL パターンマッチで照合"""
        livedoor_id = self._extract_livedoor_id(livedoor_article['url'])
        hatena_id = self._extract_hatena_id(hatena_article['url'])
        
        return bool(livedoor_id and hatena_id and livedoor_id == hatena_id)

    def _match_by_title_and_date(self, livedoor_article: Dict, hatena_article: Dict) -> Tuple[bool, str]:
        """タイトル + 日時マッチで照合"""
        # タイトル完全一致
        livedoor_title = self._normalize_text(livedoor_article.get('title', ''))
        hatena_title = self._normalize_text(hatena_article.get('title', ''))
        
        if not livedoor_title or not hatena_title or livedoor_title != hatena_title:
            return False, ""
        
        # 投稿日を比較
        livedoor_dt = self._parse_datetime(livedoor_article.get('published_at', ''))
        hatena_dt = self._parse_datetime(hatena_article.get('published_at', ''))
        
        if not livedoor_dt or not hatena_dt:
            return False, ""
        
        # 投稿日が完全一致
        if livedoor_dt.date() == hatena_dt.date():
            return True, "title_date_exact"
        
        # 投稿日の年月が一致
        if (livedoor_dt.year == hatena_dt.year and
            livedoor_dt.month == hatena_dt.month):
            return True, "title_date_month"
        
        return False, ""

    def _detect_differences(self, matched_livedoor: Dict, matched_hatena: Dict, 
                            match_reason: str) -> List[str]:
        """URL マッチした記事の差異を検出"""
        differences = []
        
        # タイトル差異
        if (self._normalize_text(matched_livedoor.get('title', '')) !=
            self._normalize_text(matched_hatena.get('title', ''))):
            differences.append(f"title_mismatch")
        
        # 投稿日差異
        livedoor_dt = self._parse_datetime(matched_livedoor.get('published_at', ''))
        hatena_dt = self._parse_datetime(matched_hatena.get('published_at', ''))
        
        if livedoor_dt and hatena_dt:
            day_diff = abs((livedoor_dt - hatena_dt).days)
            if day_diff > 7:
                differences.append(f"date_diff_{day_diff}days")
        
        return differences

    def compare_all(self) -> bool:
        """全記事を比較"""
        logger.info("Starting article comparison...")
        start_time = datetime.now()
        
        # Step 1: Livedoor ごとに最良のマッチを探す
        for livedoor_article in self.livedoor_articles:
            best_match = None
            best_reason = None
            differences = []
            
            # 優先度 1: URL マッチ
            for hatena_article in self.hatena_articles:
                if hatena_article['article_id'] in self.matched_hatena_ids:
                    continue
                
                if self._match_by_url(livedoor_article, hatena_article):
                    best_match = hatena_article
                    best_reason = "url_match"
                    differences = self._detect_differences(
                        livedoor_article, hatena_article, best_reason
                    )
                    break
            
            # 優先度 2: タイトル + 日時マッチ
            if not best_match:
                for hatena_article in self.hatena_articles:
                    if hatena_article['article_id'] in self.matched_hatena_ids:
                        continue
                    
                    # 下書きは対象外
                    if hatena_article.get('is_draft'):
                        continue
                    
                    is_match, match_type = self._match_by_title_and_date(
                        livedoor_article, hatena_article
                    )
                    if is_match:
                        best_match = hatena_article
                        best_reason = match_type
                        break
            
            # 結果を記録
            if best_match:
                self.matched_livedoor_ids.add(livedoor_article['article_id'])
                self.matched_hatena_ids.add(best_match['article_id'])
                
                # 差異がある場合は要確認、ない場合は移行済み
                status = "needs_review" if differences else "matched"
                
                if status == "needs_review":
                    self.stats['needs_review'] += 1
                else:
                    self.stats['matched'] += 1
                
                if best_reason == "url_match":
                    self.stats['url_matched'] += 1
                elif best_reason in ["title_date_exact", "title_date_month"]:
                    self.stats['title_date_matched'] += 1
                
                self.comparison_results.append({
                    'livedoor_id': livedoor_article['article_id'],
                    'livedoor_url': livedoor_article['url'],
                    'livedoor_title': livedoor_article.get('title', ''),
                    'livedoor_date': livedoor_article.get('published_at', ''),
                    'hatena_id': best_match['article_id'],
                    'hatena_url': best_match['url'],
                    'hatena_title': best_match.get('title', ''),
                    'hatena_date': best_match.get('published_at', ''),
                    'status': status,
                    'match_reason': best_reason,
                    'diff_notes': '; '.join(differences) if differences else '',
                })
            else:
                # 未移行
                self.stats['unmatched_livedoor'] += 1
                self.comparison_results.append({
                    'livedoor_id': livedoor_article['article_id'],
                    'livedoor_url': livedoor_article['url'],
                    'livedoor_title': livedoor_article.get('title', ''),
                    'livedoor_date': livedoor_article.get('published_at', ''),
                    'hatena_id': '',
                    'hatena_url': '',
                    'hatena_title': '',
                    'hatena_date': '',
                    'status': 'unmatched',
                    'match_reason': '',
                    'diff_notes': '',
                })
        
        # Step 2: Hatena のみの記事を検出
        for hatena_article in self.hatena_articles:
            if hatena_article['article_id'] not in self.matched_hatena_ids:
                # 公開記事のみを新規として扱う
                if not hatena_article.get('is_draft'):
                    self.stats['new_hatena'] += 1
                    self.comparison_results.append({
                        'livedoor_id': '',
                        'livedoor_url': '',
                        'livedoor_title': '',
                        'livedoor_date': '',
                        'hatena_id': hatena_article['article_id'],
                        'hatena_url': hatena_article['url'],
                        'hatena_title': hatena_article.get('title', ''),
                        'hatena_date': hatena_article.get('published_at', ''),
                        'status': 'new',
                        'match_reason': '',
                        'diff_notes': '',
                    })
        
        elapsed = (datetime.now() - start_time).total_seconds()
        
        # ロギング
        logger.info("=" * 60)
        logger.info("Comparison Results")
        logger.info("=" * 60)
        logger.info(f"Total Livedoor articles: {self.stats['total_livedoor']}")
        logger.info(f"Total Hatena articles: {self.stats['total_hatena']} "
                   f"({self.stats['hatena_published']} published, "
                   f"{self.stats['hatena_draft']} draft)")
        logger.info(f"\nMatched articles: {self.stats['matched']}")
        logger.info(f"  - By URL match: {self.stats['url_matched']}")
        logger.info(f"  - By title + date: {self.stats['title_date_matched']}")
        logger.info(f"  - Needs review: {self.stats['needs_review']}")
        logger.info(f"Unmatched (Livedoor only): {self.stats['unmatched_livedoor']}")
        logger.info(f"New (Hatena only): {self.stats['new_hatena']}")
        
        if self.stats['total_livedoor'] > 0:
            migration_rate = (self.stats['matched'] / self.stats['total_livedoor']) * 100
            logger.info(f"Migration confirmation rate: {migration_rate:.1f}%")
        
        logger.info(f"Elapsed time: {elapsed:.2f} seconds")
        
        # 整合性確認
        self._verify_consistency()
        
        return True

    def _verify_consistency(self):
        """比較結果の整合性を確認"""
        logger.info("\n" + "=" * 60)
        logger.info("Consistency Check")
        logger.info("=" * 60)
        
        # 計算式の整合性確認
        livedoor_public = self.stats['total_livedoor']  # 全て公開記事（下書きは含まない）
        
        matched_count = self.stats['matched']
        unmatched_count = self.stats['unmatched_livedoor']
        needs_review_count = self.stats['needs_review']
        
        # Livedoor 側の整合性
        livedoor_total = matched_count + unmatched_count + needs_review_count
        
        if livedoor_total == livedoor_public:
            logger.info(f"✅ Livedoor consistency: {matched_count} + {unmatched_count} + "
                       f"{needs_review_count} = {livedoor_public} ✓")
        else:
            logger.warning(f"⚠️ Livedoor consistency mismatch: "
                          f"{matched_count} + {unmatched_count} + {needs_review_count} = "
                          f"{livedoor_total}, expected {livedoor_public}")
        
        # Hatena 側の整合性
        hatena_public = self.stats['hatena_published']
        hatena_draft = self.stats['hatena_draft']
        hatena_new = self.stats['new_hatena']
        
        # 公開記事 = マッチ済み + Hatena独自 + 要確認
        hatena_public_expected = matched_count + hatena_new + self.stats['needs_review']
        
        logger.info(f"📊 Hatena articles:")
        logger.info(f"  - Published: {hatena_public}")
        logger.info(f"  - Draft: {hatena_draft}")
        logger.info(f"  - Total: {hatena_public + hatena_draft}")
        
        # 月別統計の合計確認
        livedoor_month_total = sum(self.livedoor_by_month.values())
        if livedoor_month_total == self.stats['total_livedoor']:
            logger.info(f"✅ Monthly breakdown matches total: {livedoor_month_total} ✓")
        else:
            logger.warning(f"⚠️ Monthly breakdown mismatch: "
                          f"sum = {livedoor_month_total}, total = {self.stats['total_livedoor']}")



    def save_to_csv(self, output_file: Path = OUTPUT_CSV):
        """結果を CSV で保存"""
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        fieldnames = [
            'livedoor_id', 'livedoor_url', 'livedoor_title', 'livedoor_date',
            'hatena_id', 'hatena_url', 'hatena_title', 'hatena_date',
            'status', 'match_reason', 'diff_notes'
        ]
        
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self.comparison_results)
        
        logger.info(f"CSV saved to: {output_file}")

    def save_to_markdown(self, output_file: Path = OUTPUT_MD):
        """結果を Markdown レポートで保存"""
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        # マッチングの内訳を集計
        url_match_ok = sum(1 for r in self.comparison_results 
                          if r['match_reason'] == 'url_match' and r['diff_notes'] == '')
        url_match_review = sum(1 for r in self.comparison_results 
                              if r['match_reason'] == 'url_match' and r['diff_notes'] != '')
        title_date_match = sum(1 for r in self.comparison_results 
                              if r['match_reason'] in ['title_date_exact', 'title_date_month'])
        
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write("# ブログ記事照合レポート\n\n")
            
            f.write(f"**生成日時**: {datetime.now().isoformat()}\n\n")
            
            f.write("## 取得方法\n\n")
            f.write("- **Livedoor**: RSS フィード + サイトマップ（月別）\n")
            f.write("- **Hatena**: AtomPub API（ページネーション対応）\n\n")
            
            f.write("## 統計情報\n\n")
            f.write("### 記事数\n")
            f.write(f"- Livedoor 記事数: **{self.stats['total_livedoor']}**\n")
            f.write(f"- Hatena 記事数: **{self.stats['total_hatena']}**\n")
            f.write(f"  - 公開記事: {self.stats['hatena_published']}\n")
            f.write(f"  - 下書き: {self.stats['hatena_draft']}\n\n")
            
            f.write("### 照合結果\n")
            f.write(f"- **移行済み**: {self.stats['matched']} 件\n")
            f.write(f"  - URL 一致: {url_match_ok} 件（差異なし）\n")
            f.write(f"  - URL 一致: {url_match_review} 件（要確認）\n")
            f.write(f"  - タイトル+日時一致: {title_date_match} 件\n")
            f.write(f"- **未移行**: {self.stats['unmatched_livedoor']} 件（Livedoor のみ）\n")
            f.write(f"- **新規**: {self.stats['new_hatena']} 件（Hatena のみ）\n")
            f.write(f"- **要確認**: {self.stats['needs_review']} 件\n\n")
            
            if self.stats['total_livedoor'] > 0:
                rate = (self.stats['matched'] / self.stats['total_livedoor']) * 100
                f.write(f"### 移行確認率\n")
                f.write(f"**{rate:.1f}%** ({self.stats['matched']}/{self.stats['total_livedoor']})\n\n")
            
            f.write("## 月別統計（Livedoor）\n\n")
            f.write("| 月 | 記事数 |\n")
            f.write("|---|---|\n")
            for month in sorted(self.livedoor_by_month.keys()):
                f.write(f"| {month} | {self.livedoor_by_month[month]} |\n")
            f.write("\n")
            
            f.write("## 要確認記事（差異検出）\n\n")
            review_items = [r for r in self.comparison_results if r['status'] == 'needs_review']
            if review_items:
                for item in review_items[:20]:  # 最初の 20 件のみ表示
                    f.write(f"- **{item['livedoor_title']}**\n")
                    f.write(f"  - Livedoor: {item['livedoor_url']}\n")
                    f.write(f"  - Hatena: {item['hatena_url']}\n")
                    if item['diff_notes']:
                        f.write(f"  - 差異: {item['diff_notes']}\n")
                if len(review_items) > 20:
                    f.write(f"\n... 他 {len(review_items) - 20} 件\n")
            else:
                f.write("要確認記事はありません。\n")
            
            f.write("\n")
        
        logger.info(f"Markdown report saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description='Compare articles between Livedoor and Hatena blogs'
    )
    parser.add_argument(
        '--livedoor',
        type=Path,
        default=LIVEDOOR_FILE,
        help=f'Livedoor articles JSON (default: {LIVEDOOR_FILE})'
    )
    parser.add_argument(
        '--hatena',
        type=Path,
        default=HATENA_FILE,
        help=f'Hatena articles JSON (default: {HATENA_FILE})'
    )
    parser.add_argument(
        '--output-csv',
        type=Path,
        default=OUTPUT_CSV,
        help=f'Output CSV file (default: {OUTPUT_CSV})'
    )
    parser.add_argument(
        '--output-md',
        type=Path,
        default=OUTPUT_MD,
        help=f'Output Markdown file (default: {OUTPUT_MD})'
    )
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    comparator = ArticleComparator()
    
    # JSON ファイルを読み込み
    if not comparator.load_livedoor_articles(args.livedoor):
        return 1
    if not comparator.load_hatena_articles(args.hatena):
        return 1
    
    # 比較を実行
    if not comparator.compare_all():
        return 1
    
    # 結果を保存
    comparator.save_to_csv(args.output_csv)
    comparator.save_to_markdown(args.output_md)
    
    logger.info("✅ Comparison completed successfully")
    return 0


if __name__ == '__main__':
    sys.exit(main())
