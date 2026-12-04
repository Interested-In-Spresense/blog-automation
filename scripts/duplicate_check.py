#!/usr/bin/env python3
"""
はてなブログの記事から重複候補を検出するスクリプト

機能:
- APIから全記事を取得（ページネーション対応）
- 公開記事と下書き記事の両方を対象
- 記事ID、公開URL、タイトル、本文による重複チェック
- 重複候補を公開日時順に表示
"""

import os
import sys
import logging
import requests
from pathlib import Path
from typing import Optional, List, Dict, Tuple
from datetime import datetime
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
import base64

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class DuplicateChecker:
    """重複チェッカー"""
    
    def __init__(self, hatena_id: str, blog_id: str, api_key: str):
        """初期化
        
        Args:
            hatena_id: はてなID
            blog_id: ブログID（例: spresense.hatenablog.com）
            api_key: APIキー
        """
        self.hatena_id = hatena_id
        self.blog_id = blog_id
        self.api_key = api_key
        self.session = requests.Session()
        
        # Basic認証
        auth_string = base64.b64encode(
            f"{hatena_id}:{api_key}".encode('utf-8')
        ).decode('ascii')
        self.session.headers.update({
            'Authorization': f'Basic {auth_string}'
        })
    
    def check_duplicate(self, title: str, content: str, entry_id: Optional[str] = None) -> Tuple[bool, Optional[Dict]]:
        """重複チェック
        
        Args:
            title: 記事タイトル
            content: 記事本文
            entry_id: 記事ID（更新時のスキップ用）
        
        Returns:
            (is_duplicate, duplicate_candidate)
        """
        logger.info("はてなブログから全記事を取得中...")
        
        # 全記事を取得
        articles, success = self._fetch_all_articles()
        if not success or not articles:
            logger.error("❌ 記事の取得に失敗しました。投稿を中止します。")
            return True, None  # 取得失敗 = 投稿禁止
        
        logger.info(f"✅ {len(articles)}件の記事を取得しました")
        
        # 重複チェック
        for article in articles:
            # 更新時は同一entry_idはスキップ
            if entry_id and article.get('entry_id') == entry_id:
                continue
            
            # 記事ID一致
            if article.get('entry_id') == entry_id:
                return True, {
                    'reason': '同一entry_id',
                    'article': article
                }
            
            # 公開URL一致
            if article.get('url') and article['url'] == entry_id:
                return True, {
                    'reason': '公開URL一致',
                    'article': article
                }
            
            # タイトル一致
            if article.get('title') == title:
                return True, {
                    'reason': 'タイトル完全一致',
                    'article': article
                }
            
            # 本文完全一致
            if article.get('content') == content:
                return True, {
                    'reason': '本文完全一致',
                    'article': article
                }
            
            # 本文の類似性チェック（90%以上一致）
            similarity = self._calculate_similarity(content, article.get('content', ''))
            if similarity > 0.9:
                return True, {
                    'reason': f'本文が{similarity*100:.1f}%一致',
                    'article': article,
                    'similarity': similarity
                }
        
        return False, None
    
    def find_duplicates_in_blog(self) -> List[Dict]:
        """既存記事から重複候補を抽出
        
        Returns:
            重複候補のリスト（公開日時順）
        """
        logger.info("はてなブログから全記事を取得中...")
        
        articles, success = self._fetch_all_articles()
        if not success:
            logger.error("❌ 記事の取得に失敗しました。")
            return []
        
        logger.info(f"✅ {len(articles)}件の記事を取得しました")
        
        duplicates = []
        seen = {}
        
        for article in articles:
            key = article.get('title', '')
            
            if key in seen:
                # 重複検出
                duplicates.append({
                    'title': key,
                    'articles': [seen[key], article]
                })
            else:
                seen[key] = article
        
        # 公開日時順にソート
        for dup in duplicates:
            dup['articles'].sort(
                key=lambda x: x.get('published', ''),
                reverse=False
            )
        
        return duplicates
    
    def _fetch_all_articles(self) -> Tuple[List[Dict], bool]:
        """全記事をページネーション対応で取得
        
        Returns:
            (articles, success)
        """
        articles = []
        url = self._get_collection_url()
        page = 1
        
        try:
            while True:
                logger.info(f"ページ {page} を取得中...")
                
                response = self.session.get(
                    url,
                    params={'page': page},
                    timeout=10
                )
                
                if response.status_code != 200:
                    logger.error(f"❌ HTTPエラー: {response.status_code}")
                    return articles, False
                
                # Atomフィードをパース
                try:
                    root = ET.fromstring(response.content)
                except ET.ParseError as e:
                    logger.error(f"❌ XMLパース失敗: {e}")
                    return articles, False
                
                # エントリを抽出
                entries = root.findall(
                    './/{http://www.w3.org/2005/Atom}entry'
                )
                
                if not entries:
                    logger.info(f"ページ {page}: エントリなし（取得完了）")
                    break
                
                logger.info(f"ページ {page}: {len(entries)}件")
                
                for entry in entries:
                    article = self._parse_entry(entry)
                    if article:
                        articles.append(article)
                
                page += 1
            
            logger.info(f"✅ 全記事取得完了: {len(articles)}件")
            return articles, True
        
        except requests.exceptions.RequestException as e:
            logger.error(f"❌ ネットワークエラー: {e}")
            return articles, False
    
    def _parse_entry(self, entry: ET.Element) -> Optional[Dict]:
        """Atomエントリをパース
        
        Returns:
            記事メタデータ
        """
        ns = {
            'atom': 'http://www.w3.org/2005/Atom',
            'app': 'http://www.w3.org/2007/app'
        }
        
        try:
            # タイトル
            title_elem = entry.find('atom:title', ns)
            title = title_elem.text if title_elem is not None else ''
            
            # 本文
            content_elem = entry.find('atom:content', ns)
            content = content_elem.text if content_elem is not None else ''
            
            # 公開日時
            published_elem = entry.find('atom:published', ns)
            published = published_elem.text if published_elem is not None else ''
            
            # 公開URL（rel="alternate"）
            url = None
            for link in entry.findall('atom:link', ns):
                if link.get('rel') == 'alternate':
                    url = link.get('href')
                    break
            
            # 記事ID（rel="edit"のhref）
            entry_id = None
            for link in entry.findall('atom:link', ns):
                if link.get('rel') == 'edit':
                    edit_url = link.get('href')
                    # URLから記事IDを抽出
                    if edit_url:
                        parts = edit_url.split('/')
                        entry_id = parts[-1] if parts else None
                    break
            
            # 下書きフラグ
            draft_elem = entry.find('app:control/app:draft', ns)
            draft = draft_elem.text == 'yes' if draft_elem is not None else False
            
            return {
                'title': title,
                'content': content,
                'entry_id': entry_id,
                'url': url,
                'published': published,
                'draft': draft
            }
        
        except Exception as e:
            logger.warning(f"⚠️ エントリのパースに失敗: {e}")
            return None
    
    def _get_collection_url(self) -> str:
        """AtomPub APIのコレクションURL取得"""
        return f"https://blog.hatena.ne.jp/{self.hatena_id}/{self.blog_id}/atom/entry"
    
    def _calculate_similarity(self, str1: str, str2: str) -> float:
        """テキスト類似度を計算（0.0-1.0）"""
        if not str1 or not str2:
            return 0.0
        
        matcher = SequenceMatcher(None, str1, str2)
        return matcher.ratio()


def check_duplicate_before_publish(title: str, content: str) -> Tuple[bool, Optional[str]]:
    """投稿前の重複チェック
    
    Args:
        title: 記事タイトル
        content: 記事本文
    
    Returns:
        (should_proceed, error_message)
    """
    # 環境変数から認証情報を取得
    hatena_id = os.getenv('HATENA_ID')
    hatena_blog_id = os.getenv('HATENA_BLOG_ID')
    api_key = os.getenv('HATENA_API_KEY')
    
    if not all([hatena_id, hatena_blog_id, api_key]):
        logger.error("❌ 環境変数が設定されていません")
        return False, "認証情報の取得に失敗しました。投稿を中止します。"
    
    checker = DuplicateChecker(hatena_id, hatena_blog_id, api_key)
    
    is_duplicate, candidate = checker.check_duplicate(title, content)
    
    if is_duplicate:
        if candidate:
            article = candidate.get('article', {})
            msg = (
                f"⚠️ 重複の可能性があります。投稿を中止します。\n"
                f"判定理由: {candidate.get('reason', '不明')}\n"
                f"既存記事: {article.get('title', '不明')}\n"
                f"記事ID: {article.get('entry_id', 'N/A')}\n"
                f"公開URL: {article.get('url', 'N/A')}"
            )
            if 'similarity' in candidate:
                msg += f"\n類似度: {candidate['similarity']*100:.1f}%"
        else:
            msg = "❌ 記事の全件取得に失敗しました。投稿を中止します。"
        
        return False, msg
    
    return True, None


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("使用方法: python duplicate_check.py <title> <content>")
        sys.exit(1)
    
    title = sys.argv[1]
    content = sys.argv[2]
    
    should_proceed, error_msg = check_duplicate_before_publish(title, content)
    
    if not should_proceed:
        logger.error(error_msg)
        sys.exit(1)
    
    logger.info("✅ 重複チェック完了。投稿可能です。")
    sys.exit(0)
