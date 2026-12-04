#!/usr/bin/env python3
"""
はてなブログの公開記事から entry_id と published_url を取得し、
Markdownファイルに記録するスクリプト

使用方法:
  python fetch_entry_ids.py <markdown_file> <published_url>
"""

import os
import sys
import logging
import argparse
from pathlib import Path
from typing import Optional, Tuple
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


class EntryIDFetcher:
    """はてなブログ記事から entry_id を取得"""
    
    API_BASE = "https://blog.hatena.ne.jp"
    
    def __init__(self, hatena_id: str, blog_id: str, api_key: str):
        self.hatena_id = hatena_id
        self.blog_id = blog_id
        self.api_key = api_key
        self.session = requests.Session()
    
    def _get_connection_url(self) -> str:
        """AtomPub APIの接続URL"""
        return f"{self.API_BASE}/{self.hatena_id}/{self.blog_id}/atom/entry"
    
    def fetch_entry_id_from_url(self, published_url: str) -> Optional[str]:
        """公開URLから記事IDを取得
        
        Args:
            published_url: 記事の公開URL
                例: https://spresense.hatenablog.com/entry/2026/12/03/052751
        
        Returns:
            entry_id または None
        """
        try:
            # API から全記事一覧を取得
            response = self.session.get(
                self._get_connection_url(),
                auth=(self.hatena_id, self.api_key),
                params={'max-results': 100},
                timeout=10
            )
            
            if response.status_code != 200:
                logger.error(f"API エラー: {response.status_code}")
                return None
            
            # XML をパース
            root = ET.fromstring(response.text)
            ns = {
                'atom': 'http://www.w3.org/2005/Atom',
                'app': 'http://www.w3.org/2007/app'
            }
            
            # 各記事をチェック
            for entry in root.findall('atom:entry', ns):
                # rel="alternate" から公開URL を取得
                for link in entry.findall('atom:link', ns):
                    if link.get('rel') == 'alternate' and link.get('href') == published_url:
                        # rel="edit" から entry_id を取得
                        for edit_link in entry.findall('atom:link', ns):
                            if edit_link.get('rel') == 'edit':
                                edit_url = edit_link.get('href')
                                # https://blog.hatena.ne.jp/hatena_id/blog.hatenablog.com/atom/entry/12345
                                # から 12345 を抽出
                                entry_id = edit_url.rstrip('/').split('/')[-1]
                                logger.info(f"Entry ID 取得成功: {entry_id}")
                                return entry_id
            
            logger.error(f"指定されたURLが見つかりません: {published_url}")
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
    
    logger.info(f"ファイル: {file_path}")
    logger.info(f"公開URL: {published_url}")
    
    # entry_id を取得
    entry_id = fetcher.fetch_entry_id_from_url(published_url)
    if not entry_id:
        logger.error("Entry ID の取得に失敗しました")
        sys.exit(1)
    
    # ファイルを更新
    success = fetcher.update_markdown_file(file_path, entry_id, published_url)
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
