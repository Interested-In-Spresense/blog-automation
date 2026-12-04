#!/usr/bin/env python3
"""
はてなブログから全記事を取得するスクリプト（AtomPub API）

機能:
- AtomPub API エンドポイントへの GET（全記事取得）
- ページネーション処理（link rel="next" をたどる）
- 無限ループ防止（同じ URL が重複しないか確認）
- 下書き・公開記事の分類
- メタデータ抽出（title, published, updated, id, url, draft）
- JSON 出力（data/hatena-articles.json）
"""

import os
import sys
import json
import logging
import argparse
import base64
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, List, Tuple
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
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

# 定数（環境変数から取得）
HATENA_ID = os.getenv('HATENA_ID', '')
HATENA_BLOG_ID = os.getenv('HATENA_BLOG_ID', 'spresense')
HATENA_API_KEY = os.getenv('HATENA_API_KEY', '')
DATA_DIR = Path(__file__).parent.parent / "data"
OUTPUT_FILE = DATA_DIR / "hatena-articles.json"

# XML ネームスペース
NAMESPACES = {
    'atom': 'http://www.w3.org/2005/Atom',
    'app': 'http://www.w3.org/2007/app',
}

# 再試行設定
MAX_RETRIES = 3
RETRY_DELAY = 1  # 秒
TIMEOUT = 10  # 秒
MAX_PAGES = 1000  # 無限ループ防止


class HatenaFetcher:
    """はてなブログ AtomPub API から記事を取得するクラス"""

    def __init__(self, hatena_id: str = HATENA_ID, blog_id: str = HATENA_BLOG_ID, api_key: str = HATENA_API_KEY):
        self.hatena_id = hatena_id
        self.blog_id = blog_id
        self.api_key = api_key
        self.articles = []
        self.stats = {
            'total_fetched': 0,
            'published_articles': 0,
            'draft_articles': 0,
            'pages_processed': 0,
            'errors': [],
            'seen_pages': [],
            'auth_failed': False,
        }
        self.seen_urls = set()
        self.session = requests.Session()
        
        # Basic Auth 設定（API キー使用時）
        if self.api_key:
            auth_string = base64.b64encode(
                f"{self.hatena_id}:{self.api_key}".encode()
            ).decode('ascii')
            self.session.headers.update({
                'Authorization': f'Basic {auth_string}',
                'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Automation)',
            })
        else:
            self.session.headers.update({
                'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Automation)',
            })

    def fetch_with_retry(self, url: str, max_retries: int = MAX_RETRIES) -> Optional[str]:
        """URL から内容を取得（再試行付き）"""
        for attempt in range(max_retries):
            try:
                logger.debug(f"Fetching: {url} (attempt {attempt + 1}/{max_retries})")
                response = self.session.get(url, timeout=TIMEOUT)
                
                # 認証エラーを判定
                if response.status_code == 401:
                    error_msg = "❌ Authentication failed: Invalid API key or credentials"
                    logger.error(error_msg)
                    self.stats['errors'].append(error_msg)
                    self.stats['auth_failed'] = True
                    return None
                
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

    def parse_atom_feed(self, atom_content: str) -> Tuple[List[Dict], Optional[str]]:
        """Atom フィードを解析して記事リストと次ページ URL を取得"""
        articles = []
        next_url = None
        
        try:
            root = ET.fromstring(atom_content)
            
            # entry 要素を処理
            for entry in root.findall('.//atom:entry', NAMESPACES):
                try:
                    article_id = entry.findtext('atom:id', '', NAMESPACES)
                    title = entry.findtext('atom:title', '', NAMESPACES)
                    published = entry.findtext('atom:published', '', NAMESPACES)
                    updated = entry.findtext('atom:updated', '', NAMESPACES)
                    
                    # link rel="alternate" から記事 URL を取得
                    article_url = ''
                    for link in entry.findall('atom:link', NAMESPACES):
                        if link.get('rel') == 'alternate':
                            article_url = link.get('href', '')
                            break
                    
                    # 下書き状態を確認
                    is_draft = False
                    app_control = entry.find('.//app:control', NAMESPACES)
                    if app_control is not None:
                        app_draft = app_control.findtext('app:draft', '', NAMESPACES)
                        is_draft = app_draft.lower() == 'yes'
                    
                    # カテゴリーを抽出
                    categories = []
                    for category in entry.findall('atom:category', NAMESPACES):
                        term = category.get('term')
                        if term:
                            categories.append(term)
                    
                    articles.append({
                        'article_id': article_id,
                        'url': article_url,
                        'title': title.strip(),
                        'published_at': published,
                        'updated_at': updated,
                        'is_draft': is_draft,
                        'categories': categories,
                    })
                except Exception as e:
                    logger.debug(f"Error parsing entry: {e}")
                    continue
            
            # link rel="next" から次ページ URL を取得
            for link in root.findall('.//atom:link', NAMESPACES):
                if link.get('rel') == 'next':
                    next_url = link.get('href')
                    break
            
            logger.debug(f"Parsed {len(articles)} articles from feed")
        except ET.ParseError as e:
            error_msg = f"Failed to parse Atom feed: {e}"
            logger.error(error_msg)
            self.stats['errors'].append(error_msg)
        
        return articles, next_url

    def add_article(self, article: Dict) -> bool:
        """記事を追加（重複チェック付き）"""
        if article['url'] in self.seen_urls:
            logger.debug(f"Duplicate article URL: {article['url']}")
            return False
        
        self.seen_urls.add(article['url'])
        self.articles.append(article)
        self.stats['total_fetched'] += 1
        
        if article['is_draft']:
            self.stats['draft_articles'] += 1
        else:
            self.stats['published_articles'] += 1
        
        return True

    def _build_api_url(self) -> str:
        """AtomPub API URL を構築"""
        # https://blog.hatena.ne.jp/{hatena_id}/{blog_id}/atom/entry
        # Note: blog_id already includes domain (e.g., spresense.hatenablog.com)
        return f"https://blog.hatena.ne.jp/{self.hatena_id}/{self.blog_id}/atom/entry"

    def fetch_all(self) -> bool:
        """ページネーションで全記事を取得"""
        logger.info("Starting to fetch Hatena articles...")
        start_time = datetime.now()
        
        api_url = self._build_api_url()
        logger.info(f"API endpoint: {api_url}")
        
        current_url = api_url
        page_count = 0
        
        while current_url and page_count < MAX_PAGES:
            page_count += 1
            logger.info(f"Fetching page {page_count}: {current_url}")
            
            # 無限ループ防止
            if current_url in self.stats['seen_pages']:
                logger.warning(f"Infinite loop detected! Page already seen: {current_url}")
                break
            
            self.stats['seen_pages'].append(current_url)
            
            # ページを取得
            atom_content = self.fetch_with_retry(current_url)
            if not atom_content:
                # 認証失敗の場合は処理を中止
                if self.stats.get('auth_failed'):
                    logger.error("❌ Authentication failed. Aborting fetch.")
                    self._finalize(start_time)
                    return False
                logger.warning(f"Failed to fetch page {page_count}")
                break
            
            # 記事を解析
            articles, next_url = self.parse_atom_feed(atom_content)
            
            articles_added = 0
            for article in articles:
                if self.add_article(article):
                    articles_added += 1
            
            logger.info(f"  Page {page_count}: {articles_added} new articles "
                       f"(total: {self.stats['total_fetched']})")
            
            self.stats['pages_processed'] = page_count
            
            # 次ページがない場合は終了
            if not next_url:
                logger.info("No more pages available")
                break
            
            # 次ページを設定
            current_url = next_url
            time.sleep(0.5)  # API レート制限対策
        
        if page_count >= MAX_PAGES:
            error_msg = f"Maximum pages ({MAX_PAGES}) reached. Possible infinite loop."
            logger.error(error_msg)
            self.stats['errors'].append(error_msg)
        
        self._finalize(start_time)
        return len(self.articles) > 0

    def _finalize(self, start_time: datetime):
        """統計情報を計算・ログ出力"""
        elapsed = (datetime.now() - start_time).total_seconds()
        
        logger.info("=" * 60)
        logger.info("Fetch Summary")
        logger.info("=" * 60)
        logger.info(f"Total articles fetched: {self.stats['total_fetched']}")
        logger.info(f"  - Published: {self.stats['published_articles']}")
        logger.info(f"  - Draft: {self.stats['draft_articles']}")
        logger.info(f"Pages processed: {self.stats['pages_processed']}")
        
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
                'blog_id': self.blog_id,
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
        description='Fetch all articles from Hatena blog'
    )
    parser.add_argument(
        '--hatena-id',
        default=HATENA_ID,
        help=f'Hatena ID (default: {HATENA_ID})'
    )
    parser.add_argument(
        '--blog-id',
        default=HATENA_BLOG_ID,
        help=f'Hatena blog ID (default: {HATENA_BLOG_ID})'
    )
    parser.add_argument(
        '--api-key',
        default=HATENA_API_KEY,
        help='Hatena API key (from HATENA_API_KEY env var)'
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
    
    if not args.api_key and not HATENA_API_KEY:
        logger.error("❌ No API key provided. Set HATENA_API_KEY environment variable.")
        logger.error("   Exiting due to authentication failure.")
        return 1
    
    fetcher = HatenaFetcher(hatena_id=args.hatena_id, blog_id=args.blog_id, api_key=args.api_key)
    success = fetcher.fetch_all()
    
    if success and fetcher.articles:
        fetcher.save_to_json(args.output)
        logger.info(f"✅ Successfully fetched {len(fetcher.articles)} articles")
        return 0
    else:
        logger.error("❌ Failed to fetch articles or authentication error")
        return 1


if __name__ == '__main__':
    sys.exit(main())
