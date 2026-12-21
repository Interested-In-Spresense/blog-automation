#!/usr/bin/env python3
"""
はてなブログの公開記事から entry_id と published_url を取得し、
Markdownファイルに記録するスクリプト

使用方法:
  python fetch_entry_ids.py <markdown_file> <published_url> [entry_id]
"""

import os
import sys
import logging
import argparse
import base64
import time
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import xml.etree.ElementTree as ET

try:
    import yaml
    import requests
except ImportError as e:
    print(f"Error: Required package not found. {e}")
    print("Install dependencies with: pip install -r requirements.txt")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# XML ネームスペース（fetch_hatena.py と共通化）
NAMESPACES = {
    'atom': 'http://www.w3.org/2005/Atom',
    'app': 'http://www.w3.org/2007/app',
}

# 再試行設定（fetch_hatena.py と共通化）
MAX_RETRIES = 3
RETRY_DELAY = 1
TIMEOUT = 10
MAX_PAGES = 1000


class EntryIDFetcher:
    """はてなブログ記事から entry_id を取得（fetch_hatena.py と同じロジック）"""
    
    API_BASE = "https://blog.hatena.ne.jp"
    
    def __init__(self, hatena_id: str, blog_id: str, api_key: str):
        self.hatena_id = hatena_id
        self.blog_id = blog_id
        self.api_key = api_key
        self.session = requests.Session()
        self.stats = {
            'pages_fetched': 0,
            'articles_checked': 0,
            'entry_found': False,
            'errors': [],
        }
        
        # Basic Auth 設定
        auth_string = base64.b64encode(
            f"{self.hatena_id}:{self.api_key}".encode()
        ).decode('ascii')
        self.session.headers.update({
            'Authorization': f'Basic {auth_string}',
            'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Automation)',
        })
    
    def _get_connection_url(self) -> str:
        """AtomPub APIの接続URL"""
        return f"{self.API_BASE}/{self.hatena_id}/{self.blog_id}/atom/entry"
    
    def _fetch_with_retry(self, url: str) -> Optional[str]:
        """URL から内容を取得（再試行付き、fetch_hatena.py と共通化）"""
        for attempt in range(MAX_RETRIES):
            try:
                logger.debug(f"Fetching: {url} (attempt {attempt + 1}/{MAX_RETRIES})")
                response = self.session.get(url, timeout=TIMEOUT)
                
                if response.status_code == 401:
                    error_msg = "❌ Authentication failed: Invalid API key or credentials"
                    logger.error(error_msg)
                    self.stats['errors'].append(error_msg)
                    return None
                
                response.raise_for_status()
                return response.text
            except requests.RequestException as e:
                logger.warning(f"Error fetching {url}: {e}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)
        
        error_msg = f"Failed to fetch {url} after {MAX_RETRIES} retries"
        logger.error(error_msg)
        self.stats['errors'].append(error_msg)
        return None
    
    def _parse_atom_feed(self, atom_content: str) -> Tuple[List[Dict], Optional[str]]:
        """Atom フィードを解析して記事リストと次ページ URL を取得（fetch_hatena.py と共通化）"""
        articles = []
        next_url = None
        
        try:
            root = ET.fromstring(atom_content)
            
            # entry 要素を処理
            for entry in root.findall('.//atom:entry', NAMESPACES):
                try:
                    title = entry.findtext('atom:title', '', NAMESPACES)
                    published = entry.findtext('atom:published', '', NAMESPACES)
                    
                    # link rel="alternate" から記事 URL を取得
                    article_url = ''
                    entry_id = None
                    for link in entry.findall('atom:link', NAMESPACES):
                        if link.get('rel') == 'alternate':
                            article_url = link.get('href', '')
                        elif link.get('rel') == 'edit':
                            # rel="edit" から entry_id を抽出
                            edit_url = link.get('href', '')
                            entry_id = edit_url.rstrip('/').split('/')[-1]
                    
                    # 下書き状態を確認
                    is_draft = False
                    app_control = entry.find('.//app:control', NAMESPACES)
                    if app_control is not None:
                        app_draft = app_control.findtext('app:draft', '', NAMESPACES)
                        is_draft = app_draft.lower() == 'yes'
                    
                    articles.append({
                        'url': article_url,
                        'entry_id': entry_id,
                        'title': title.strip(),
                        'published_at': published,
                        'is_draft': is_draft,
                    })
                except Exception as e:
                    logger.debug(f"Error parsing entry: {e}")
                    continue
            
            # link rel="next" から次ページ URL を取得（fetch_hatena.py と共通化）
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
    
    def _verify_entry_by_id(self, entry_id: str) -> Optional[Dict]:
        """entry_id で直接記事を取得して検証（新規最適化）
        
        Args:
            entry_id: Entry ID
        
        Returns:
            記事情報辞書 または None
        """
        try:
            url = f"{self._get_connection_url()}/{entry_id}"
            logger.info(f"🔍 Verifying entry_id: {entry_id}")
            response_text = self._fetch_with_retry(url)
            
            if not response_text:
                return None
            
            # 記事データをパース
            root = ET.fromstring(response_text)
            entry = root.find('.//atom:entry', NAMESPACES)
            
            if entry is None:
                logger.warning(f"Entry not found for ID: {entry_id}")
                return None
            
            # 記事情報を抽出
            title = entry.findtext('atom:title', '', NAMESPACES)
            published = entry.findtext('atom:published', '', NAMESPACES)
            
            # link rel="alternate" から公開 URL を取得
            article_url = None
            for link in entry.findall('atom:link', NAMESPACES):
                if link.get('rel') == 'alternate':
                    article_url = link.get('href')
                    break
            
            # 下書き状態を確認
            is_draft = False
            app_control = entry.find('.//app:control', NAMESPACES)
            if app_control is not None:
                app_draft = app_control.findtext('app:draft', '', NAMESPACES)
                is_draft = app_draft.lower() == 'yes'
            
            logger.info(f"✅ Entry verified: {entry_id} (URL: {article_url})")
            
            return {
                'url': article_url,
                'entry_id': entry_id,
                'title': title.strip(),
                'published_at': published,
                'is_draft': is_draft,
            }
        except Exception as e:
            logger.error(f"Error verifying entry {entry_id}: {e}")
            return None
    
    def fetch_entry_id_from_url(self, published_url: str, entry_id: Optional[str] = None) -> Optional[str]:
        """公開URLから記事IDを取得
        
        Args:
            published_url: 記事の公開URL
                例: https://spresense.hatenablog.com/entry/2026/12/03/052751
            entry_id: 既に設定されている entry_id（検証用）
        
        Returns:
            entry_id または None
        """
        try:
            # 最適化：entry_id が既に設定されている場合は検証のみ
            if entry_id:
                logger.info(f"📝 entry_id已设置: {entry_id}")
                article = self._verify_entry_by_id(entry_id)
                if article:
                    # URL が一致するか検証
                    if article['url'] == published_url:
                        logger.info(f"✅ entry_id と published_url が一致しました")
                        self.stats['entry_found'] = True
                        return entry_id
                    else:
                        logger.error(f"❌ URL が一致しません:")
                        logger.error(f"   期待: {published_url}")
                        logger.error(f"   実際: {article['url']}")
                        return None
                else:
                    logger.warning(f"⚠️  entry_id {entry_id} が見つかりません。全記事から検索します。")
            
            # 全記事から検索（ページネーション対応）
            logger.info(f"🔍 Searching all articles for URL: {published_url}")
            current_url = self._get_connection_url()
            seen_pages = set()
            
            while current_url and self.stats['pages_fetched'] < MAX_PAGES:
                # 無限ループ防止
                if current_url in seen_pages:
                    logger.warning("⚠️  Infinite loop detected, stopping pagination")
                    break
                seen_pages.add(current_url)
                
                # ページを取得
                logger.debug(f"Fetching page {self.stats['pages_fetched'] + 1}: {current_url}")
                response_text = self._fetch_with_retry(current_url)
                
                if not response_text:
                    logger.error(f"Failed to fetch page")
                    break
                
                # XML をパース
                articles, next_url = self._parse_atom_feed(response_text)
                self.stats['pages_fetched'] += 1
                self.stats['articles_checked'] += len(articles)
                
                logger.info(f"📄 ページ {self.stats['pages_fetched']}: {len(articles)} 件の記事を処理中...")
                
                # 各記事をチェック
                for article in articles:
                    if article['url'] == published_url:
                        logger.info(f"✅ 記事が見つかりました (ID: {article['entry_id']})")
                        self.stats['entry_found'] = True
                        return article['entry_id']
                
                # 次のページへ
                current_url = next_url
            
            logger.error(f"❌ 指定されたURLが見つかりません: {published_url}")
            logger.info(f"📊 検索統計: ページ数={self.stats['pages_fetched']}, 記事数={self.stats['articles_checked']}")
            return None
        except Exception as e:
            logger.error(f"エラー: {e}")
            return None
    
    def update_markdown_file(self, file_path: Path, entry_id: str, published_url: str) -> bool:
        """Markdownファイルに entry_id と published_url を追加
        
        Args:
            file_path: Markdownファイルパス
            entry_id: Entry ID
            published_url: 公開URL
        
        Returns:
            成功時 True
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Front Matter の抽出
            if not content.startswith('---'):
                logger.error("Front Matterが見つかりません")
                return False
            
            parts = content.split('---', 2)
            if len(parts) < 3:
                logger.error("Front Matterの形式が不正です")
                return False
            
            # YAML をパース・修正
            front_matter_str = parts[1].strip()
            body = parts[2]
            
            front_matter = yaml.safe_load(front_matter_str)
            front_matter['entry_id'] = entry_id
            front_matter['published_url'] = published_url
            
            # YAML をダンプ（コメント保持のため手動処理）
            updated_front_matter = yaml.dump(front_matter, allow_unicode=True, sort_keys=False)
            
            # ファイルを更新
            updated_content = f"---\n{updated_front_matter}---\n{body}"
            
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(updated_content)
            
            logger.info(f"ファイルを更新しました: {file_path}")
            return True
        except Exception as e:
            logger.error(f"ファイル更新エラー: {e}")
            return False


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description='はてなブログ記事から entry_id を取得して Markdown に記録'
    )
    parser.add_argument(
        'file',
        help='更新するMarkdownファイルパス'
    )
    parser.add_argument(
        'published_url',
        help='記事の公開URL'
    )
    parser.add_argument(
        '--entry-id',
        help='既に設定されている entry_id（検証用）'
    )
    
    args = parser.parse_args()
    
    # 認証情報の確認
    hatena_id = os.getenv('HATENA_ID')
    hatena_api_key = os.getenv('HATENA_API_KEY')
    hatena_blog_id = os.getenv('HATENA_BLOG_ID', 'spresense.hatenablog.com')
    
    logger.info(f"HATENA_ID: {'***' if hatena_id else 'NOT SET'}")
    logger.info(f"HATENA_API_KEY: {'***' if hatena_api_key else 'NOT SET'}")
    logger.info(f"HATENA_BLOG_ID: {hatena_blog_id!r}")
    
    if not hatena_id or not hatena_api_key:
        logger.error("環境変数 HATENA_ID, HATENA_API_KEY が設定されていません")
        sys.exit(1)
    
    # 実行
    fetcher = EntryIDFetcher(hatena_id, hatena_blog_id, hatena_api_key)
    
    file_path = Path(args.file)
    published_url = args.published_url
    entry_id = args.entry_id
    
    logger.info(f"📄 ファイル: {file_path}")
    logger.info(f"🔗 公開URL: {published_url}")
    if entry_id:
        logger.info(f"📝 entry_id（検証用）: {entry_id}")
    
    # entry_id を取得・検証
    result_entry_id = fetcher.fetch_entry_id_from_url(published_url, entry_id)
    if not result_entry_id:
        logger.error("❌ Entry ID の取得に失敗しました")
        logger.error(f"📊 統計: pages={fetcher.stats['pages_fetched']}, articles={fetcher.stats['articles_checked']}")
        if fetcher.stats['errors']:
            for error in fetcher.stats['errors']:
                logger.error(f"   {error}")
        sys.exit(1)
    
    # ファイルを更新
    success = fetcher.update_markdown_file(file_path, result_entry_id, published_url)
    
    if success:
        logger.info(f"✅ 完了")
        logger.info(f"📊 統計: pages={fetcher.stats['pages_fetched']}, articles={fetcher.stats['articles_checked']}, entry_found={fetcher.stats['entry_found']}")
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
