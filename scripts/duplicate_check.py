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
import base64
from pathlib import Path
from typing import Optional, List, Dict, Tuple
from datetime import datetime
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
import time

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# XML ネームスペース
NAMESPACES = {
    'atom': 'http://www.w3.org/2005/Atom',
    'app': 'http://www.w3.org/2007/app',
}

# 再試行設定
MAX_RETRIES = 3
RETRY_DELAY = 1
TIMEOUT = 10
MAX_PAGES = 1000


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
        self.seen_urls = set()
        
        # Basic認証
        auth_string = base64.b64encode(
            f"{hatena_id}:{api_key}".encode('utf-8')
        ).decode('ascii')
        self.session.headers.update({
            'Authorization': f'Basic {auth_string}',
            'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Automation)',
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
        if not success:
            logger.error("❌ 記事の取得に失敗しました。投稿を中止します。")
            return True, None  # 取得失敗 = 投稿禁止
        
        if not articles:
            logger.error("❌ 記事が0件です。APIから記事を取得できませんでした。投稿を中止します。")
            return True, None  # 0件 = 取得失敗と判定
        
        logger.info(f"✅ {len(articles)}件の記事を取得しました")
        
        # 重複チェック
        for article in articles:
            # 更新時は同一entry_idはスキップ
            if entry_id and article.get('entry_id') == entry_id:
                continue
            
            # 記事ID一致
            if article.get('entry_id') and article.get('entry_id') == entry_id:
                return True, {
                    'reason': '同一entry_id',
                    'article': article
                }
            
            # 公開URL一致
            if article.get('url') and entry_id and article['url'] == entry_id:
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
        """全記事をページネーション対応で取得（link rel="next" 対応）
        
        Returns:
            (articles, success)
        """
        articles = []
        url = self._get_collection_url()
        page = 0
        seen_pages = set()
        
        try:
            while url and page < MAX_PAGES:
                page += 1
                logger.info(f"ページ {page} を取得中...")
                
                # 無限ループ防止
                if url in seen_pages:
                    logger.warning(f"⚠️ 無限ループを検出しました")
                    break
                seen_pages.add(url)
                
                # API呼び出し（再試行付き）
                content = self._fetch_with_retry(url)
                if content is None:
                    logger.error(f"❌ ページ {page} の取得に失敗しました")
                    return articles, False
                
                # Atomフィードをパース
                try:
                    root = ET.fromstring(content)
                except ET.ParseError as e:
                    logger.error(f"❌ XMLパース失敗: {e}")
                    return articles, False
                
                # エントリを抽出
                entries = root.findall('.//atom:entry', NAMESPACES)
                
                if not entries:
                    logger.info(f"ページ {page}: エントリなし（取得完了）")
                    break
                
                logger.info(f"ページ {page}: {len(entries)}件")
                
                for entry in entries:
                    article = self._parse_entry(entry)
                    if article:
                        articles.append(article)
                
                # 次ページのURLを取得（link rel="next"）
                url = None
                for link in root.findall('.//atom:link', NAMESPACES):
                    if link.get('rel') == 'next':
                        url = link.get('href')
                        break
                
                # レート制限対策
                if url:
                    time.sleep(0.5)
            
            if page >= MAX_PAGES:
                logger.error(f"❌ 最大ページ数({MAX_PAGES})に達しました")
                return articles, False
            
            logger.info(f"✅ 全記事取得完了: {len(articles)}件")
            return articles, True
        
        except requests.exceptions.RequestException as e:
            logger.error(f"❌ ネットワークエラー: {e}")
            return articles, False
    
    def _fetch_with_retry(self, url: str, max_retries: int = MAX_RETRIES) -> Optional[str]:
        """URL から内容を取得（再試行付き）"""
        for attempt in range(max_retries):
            try:
                response = self.session.get(url, timeout=TIMEOUT)
                
                # 認証エラーを判定
                if response.status_code == 401:
                    logger.error("❌ 認証エラー: APIキーが無効です")
                    return None
                
                if response.status_code != 200:
                    logger.warning(f"⚠️ HTTPエラー: {response.status_code}")
                    if attempt < max_retries - 1:
                        time.sleep(RETRY_DELAY)
                    continue
                
                return response.text
            except requests.exceptions.RequestException as e:
                logger.warning(f"⚠️ ネットワークエラー: {e}")
                if attempt < max_retries - 1:
                    time.sleep(RETRY_DELAY)
        
        logger.error(f"❌ {max_retries}回の再試行後も取得に失敗しました")
        return None
    
    def _parse_entry(self, entry: ET.Element) -> Optional[Dict]:
        """Atomエントリをパース
        
        Returns:
            記事メタデータ
        """
        try:
            # タイトル
            title_elem = entry.findtext('atom:title', '', NAMESPACES)
            title = title_elem.strip() if title_elem else ''
            
            # 本文
            content_elem = entry.findtext('atom:content', '', NAMESPACES)
            content = content_elem if content_elem else ''
            
            # 公開日時
            published = entry.findtext('atom:published', '', NAMESPACES)
            
            # 公開URL（rel="alternate"）
            url = None
            for link in entry.findall('atom:link', NAMESPACES):
                if link.get('rel') == 'alternate':
                    url = link.get('href')
                    break
            
            # 記事ID（rel="edit"のhref から抽出）
            entry_id = None
            for link in entry.findall('atom:link', NAMESPACES):
                if link.get('rel') == 'edit':
                    edit_url = link.get('href')
                    if edit_url:
                        parts = edit_url.split('/')
                        entry_id = parts[-1] if parts else None
                    break
            
            # 下書きフラグ
            draft_elem = entry.findtext('.//app:control/app:draft', '', NAMESPACES)
            draft = draft_elem.lower() == 'yes' if draft_elem else False
            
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

