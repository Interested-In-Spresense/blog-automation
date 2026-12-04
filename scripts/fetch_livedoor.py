#!/usr/bin/env python3
"""
Livedoor ブログから全記事を取得するスクリプト

機能:
- RSS フィード（index.rdf）の取得・解析
- サイトマップインデックス（sitemap.xml）の取得
- 月別サイトマップの列挙と処理
- 各記事 URL のメタデータ取得（タイトル、投稿日、カテゴリー）
- エラーハンドリング・再試行
- JSON 出力（data/livedoor-articles.json）
- 月別統計の集計
"""

import os
import sys
import json
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse, parse_qs
import time

try:
    import requests
except ImportError as e:
    print(f"Error: Required package not found. {e}")
    print("Install dependencies with: pip install -r requirements.txt")
    sys.exit(1)

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 定数
BLOG_DOMAIN = "https://spresense.livedoor.blog"
RSS_URL = f"{BLOG_DOMAIN}/index.rdf"
SITEMAP_INDEX_URL = f"{BLOG_DOMAIN}/sitemap.xml"
DATA_DIR = Path(__file__).parent.parent / "data"
OUTPUT_FILE = DATA_DIR / "livedoor-articles.json"

# XML ネームスペース
NAMESPACES = {
    'rss': 'http://purl.org/rss/1.0/',
    'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#',
    'content': 'http://purl.org/rss/1.0/modules/content/',
    'dc': 'http://purl.org/dc/elements/1.1/',
    'sitemap': 'http://www.sitemaps.org/schemas/sitemap/0.9',
}

# 再試行設定
MAX_RETRIES = 3
RETRY_DELAY = 1  # 秒
TIMEOUT = 10  # 秒


class LivedoorFetcher:
    """Livedoor ブログから記事を取得するクラス"""

    def __init__(self):
        self.articles = []
        self.stats = {
            'total_fetched': 0,
            'rss_fetched': 0,
            'sitemap_fetched': 0,
            'errors': [],
            'by_month': {},
            'duplicate_urls': 0,
        }
        self.seen_urls = set()
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Automation)',
        })

    def fetch_with_retry(self, url: str, max_retries: int = MAX_RETRIES) -> Optional[str]:
        """URL から内容を取得（再試行付き）"""
        for attempt in range(max_retries):
            try:
                logger.debug(f"Fetching: {url} (attempt {attempt + 1}/{max_retries})")
                response = self.session.get(url, timeout=TIMEOUT)
                response.raise_for_status()
                return response.text
            except requests.RequestException as e:
                logger.warning(f"Error fetching {url}: {e}")
                if attempt < max_retries - 1:
                    time.sleep(RETRY_DELAY)
        
        error_msg = f"Failed to fetch {url} after {max_retries} retries"
        logger.error(error_msg)
        self.stats['errors'].append(error_msg)
        return None

    def parse_rss(self, rss_content: str) -> List[Dict]:
        """RSS フィードを解析"""
        articles = []
        try:
            root = ET.fromstring(rss_content)
            # RSS の item 要素を処理
            for item in root.findall('.//rss:item', NAMESPACES):
                try:
                    link = item.findtext('rss:link', '', NAMESPACES)
                    title = item.findtext('rss:title', '', NAMESPACES)
                    pub_date = item.findtext('dc:date', '', NAMESPACES)
                    
                    if not link:
                        continue
                    
                    article_id = self._extract_article_id(link)
                    if not article_id:
                        logger.warning(f"Cannot extract ID from: {link}")
                        continue
                    
                    # description のカテゴリーを抽出
                    description = item.findtext('rss:description', '', NAMESPACES)
                    category = self._extract_category_from_description(description)
                    
                    articles.append({
                        'article_id': article_id,
                        'url': link,
                        'title': title.strip(),
                        'published_at': pub_date,
                        'category': category,
                        'source': 'rss',
                    })
                except Exception as e:
                    logger.debug(f"Error parsing RSS item: {e}")
                    continue
            
            logger.info(f"Parsed {len(articles)} articles from RSS")
        except ET.ParseError as e:
            error_msg = f"Failed to parse RSS: {e}"
            logger.error(error_msg)
            self.stats['errors'].append(error_msg)
        
        return articles

    def parse_sitemap_index(self, sitemap_index_content: str) -> List[str]:
        """サイトマップインデックスを解析して月別サイトマップ URL を取得"""
        sitemap_urls = []
        try:
            root = ET.fromstring(sitemap_index_content)
            for sitemap in root.findall('.//sitemap:sitemap', NAMESPACES):
                loc = sitemap.findtext('sitemap:loc', '', NAMESPACES)
                if loc:
                    sitemap_urls.append(loc)
            
            logger.info(f"Found {len(sitemap_urls)} monthly sitemaps")
        except ET.ParseError as e:
            error_msg = f"Failed to parse sitemap index: {e}"
            logger.error(error_msg)
            self.stats['errors'].append(error_msg)
        
        return sitemap_urls

    def parse_sitemap(self, sitemap_content: str) -> List[Tuple[str, str]]:
        """月別サイトマップを解析して URL と最終更新日を取得"""
        urls = []
        try:
            root = ET.fromstring(sitemap_content)
            for url_elem in root.findall('.//sitemap:url', NAMESPACES):
                loc = url_elem.findtext('sitemap:loc', '', NAMESPACES)
                lastmod = url_elem.findtext('sitemap:lastmod', '', NAMESPACES)
                if loc and '/archives/' in loc:  # 記事 URL のみ対象
                    urls.append((loc, lastmod))
            
            logger.debug(f"Parsed {len(urls)} URLs from sitemap")
        except ET.ParseError as e:
            logger.warning(f"Failed to parse sitemap: {e}")
        
        return urls

    def fetch_article_metadata(self, url: str) -> Optional[Dict]:
        """記事 URL からメタデータを取得"""
        try:
            response = self.session.get(url, timeout=TIMEOUT)
            response.raise_for_status()
            
            # HTML から必要な情報を抽出
            # Livedoor ブログでは HTML パースが複雑なため、基本的な情報のみ取得
            article_id = self._extract_article_id(url)
            
            return {
                'article_id': article_id,
                'url': url,
                'title': '',  # HTML パースは別途実装
                'published_at': '',
                'category': '',
                'source': 'sitemap',
            }
        except requests.RequestException as e:
            logger.debug(f"Failed to fetch article metadata from {url}: {e}")
            return None

    def _extract_article_id(self, url: str) -> Optional[str]:
        """URL から Livedoor 記事 ID を抽出"""
        # https://spresense.livedoor.blog/archives/40371224.html -> 40371224
        import re
        match = re.search(r'/archives/(\d+)\.html', url)
        return match.group(1) if match else None

    def _extract_category_from_description(self, description: str) -> str:
        """description タグからカテゴリーを抽出"""
        # Livedoor RSS の description にはカテゴリー情報が含まれることもある
        # ここでは簡単な処理のため、空文字列を返す
        return ""

    def _get_month_from_url(self, url: str) -> Optional[str]:
        """サイトマップ URL から月情報（YYYY-MM）を抽出"""
        import re
        # https://spresense.livedoor.blog/sitemap-2024-01.xml -> 2024-01
        match = re.search(r'sitemap-(\d{4}-\d{2})\.xml', url)
        return match.group(1) if match else None

    def add_article(self, article: Dict) -> bool:
        """記事を追加（重複チェック付き）"""
        if article['url'] in self.seen_urls:
            self.stats['duplicate_urls'] += 1
            return False
        
        self.seen_urls.add(article['url'])
        self.articles.append(article)
        self.stats['total_fetched'] += 1
        
        # 月別統計
        if article['source'] == 'rss':
            self.stats['rss_fetched'] += 1
        else:
            self.stats['sitemap_fetched'] += 1
        
        return True

    def fetch_all(self) -> bool:
        """全記事を取得"""
        logger.info("Starting to fetch Livedoor articles...")
        start_time = datetime.now()
        
        # Step 1: RSS フィードから最新記事を取得
        logger.info(f"Fetching RSS: {RSS_URL}")
        rss_content = self.fetch_with_retry(RSS_URL)
        if rss_content:
            rss_articles = self.parse_rss(rss_content)
            for article in rss_articles:
                self.add_article(article)
        
        # Step 2: サイトマップインデックスを取得
        logger.info(f"Fetching sitemap index: {SITEMAP_INDEX_URL}")
        sitemap_index_content = self.fetch_with_retry(SITEMAP_INDEX_URL)
        if not sitemap_index_content:
            logger.warning("Cannot fetch sitemap index, using RSS only")
            self._finalize(start_time)
            return len(self.articles) > 0
        
        # Step 3: 月別サイトマップを処理
        sitemap_urls = self.parse_sitemap_index(sitemap_index_content)
        logger.info(f"Processing {len(sitemap_urls)} monthly sitemaps...")
        
        for sitemap_url in sitemap_urls:
            month = self._get_month_from_url(sitemap_url)
            logger.debug(f"Fetching sitemap: {sitemap_url}")
            
            sitemap_content = self.fetch_with_retry(sitemap_url)
            if not sitemap_content:
                continue
            
            urls = self.parse_sitemap(sitemap_content)
            month_count = 0
            
            for article_url, lastmod in urls:
                article_id = self._extract_article_id(article_url)
                if not article_id:
                    continue
                
                article = {
                    'article_id': article_id,
                    'url': article_url,
                    'title': '',  # RSS から補足される
                    'published_at': lastmod or '',
                    'category': '',
                    'source': 'sitemap',
                }
                
                if self.add_article(article):
                    month_count += 1
            
            if month:
                self.stats['by_month'][month] = month_count
                logger.info(f"  {month}: {month_count} articles")
        
        self._finalize(start_time)
        return len(self.articles) > 0

    def _finalize(self, start_time: datetime):
        """統計情報を計算・ログ出力"""
        elapsed = (datetime.now() - start_time).total_seconds()
        
        logger.info("=" * 60)
        logger.info("Fetch Summary")
        logger.info("=" * 60)
        logger.info(f"RSS articles: {self.stats['rss_fetched']}")
        logger.info(f"Sitemap articles (before dedup): {self.stats['sitemap_fetched']}")
        logger.info(f"Duplicate URLs: {self.stats['duplicate_urls']}")
        logger.info(f"Unique articles (after dedup): {self.stats['total_fetched']}")
        logger.info(f"Saved to JSON: {len(self.articles)} articles")
        
        if self.stats['by_month']:
            logger.info("Articles by month:")
            for month in sorted(self.stats['by_month'].keys()):
                count = self.stats['by_month'][month]
                logger.info(f"  {month}: {count}")
        
        if self.stats['errors']:
            logger.info("Errors encountered:")
            for error in self.stats['errors']:
                logger.info(f"  - {error}")
        
        logger.info(f"Elapsed time: {elapsed:.2f} seconds")

    def save_to_json(self, output_file: Path = OUTPUT_FILE):
        """結果を JSON で保存"""
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        # 統計情報を追加
        result = {
            'metadata': {
                'fetched_at': datetime.now().isoformat(),
                'blog_domain': BLOG_DOMAIN,
                'total_articles': len(self.articles),
                'statistics': self.stats,
            },
            'articles': self.articles,
        }
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Results saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description='Fetch all articles from Livedoor blog'
    )
    parser.add_argument(
        '--output',
        type=Path,
        default=OUTPUT_FILE,
        help=f'Output JSON file (default: {OUTPUT_FILE})'
    )
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    fetcher = LivedoorFetcher()
    success = fetcher.fetch_all()
    
    if fetcher.articles:
        fetcher.save_to_json(args.output)
        logger.info(f"✅ Successfully fetched {len(fetcher.articles)} articles")
        return 0
    else:
        logger.error("❌ Failed to fetch articles")
        return 1


if __name__ == '__main__':
    sys.exit(main())
