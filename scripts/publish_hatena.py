#!/usr/bin/env python3
"""
はてなブログ AtomPub API を使用して記事を投稿するスクリプト

機能:
- Markdownファイルの読み込みと YAML Front Matterの解析
- 下書き投稿・公開投稿の制御
- Dry-run（検証実行）モード
- 二重投稿防止
- APIエラー処理
"""

import os
import sys
import json
import base64
import hashlib
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Tuple
from dataclasses import dataclass
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

try:
    import yaml
    import requests
    from duplicate_check import check_duplicate_before_publish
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


@dataclass
class ArticleMetadata:
    """記事メタデータ"""
    title: str
    categories: list = None
    draft: bool = True
    content: str = ""
    entry_id: Optional[str] = None
    published_url: Optional[str] = None


class HatenaAPIClient:
    """はてなブログ AtomPub API クライアント"""

    # API エンドポイント
    API_BASE = "https://blog.hatena.ne.jp"
    
    def __init__(self, hatena_id: str, blog_id: str, api_key: str, dry_run: bool = True):
        """
        初期化

        Args:
            hatena_id: はてなID
            blog_id: ブログID（例：spresense.hatenablog.com）
            api_key: APIキー
            dry_run: dry-run mode
        """
        self.hatena_id = hatena_id
        self.blog_id = blog_id
        self.api_key = api_key
        self.dry_run = dry_run
        self.session = requests.Session()
        
        # 二重投稿防止用メタデータファイル
        self.metadata_dir = Path.home() / ".blog_automation"
        self.metadata_dir.mkdir(exist_ok=True)
        self.published_file = self.metadata_dir / "published_articles.json"
    
    def _get_connection_url(self) -> str:
        """AtomPub APIの接続URL"""
        return f"{self.API_BASE}/{self.hatena_id}/{self.blog_id}/atom/entry"
    
    def _load_published_articles(self) -> Dict[str, dict]:
        """投稿済み記事の読み込み"""
        if self.published_file.exists():
            with open(self.published_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def _save_published_articles(self, data: Dict[str, dict]):
        """投稿済み記事の保存"""
        with open(self.published_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def _get_article_hash(self, title: str, content: str) -> str:
        """記事のハッシュ値を計算（二重投稿検出用）"""
        article_text = f"{title}\n{content}".encode('utf-8')
        return hashlib.sha256(article_text).hexdigest()
    
    def _is_already_published(self, title: str, content: str) -> Optional[dict]:
        """記事が既に投稿されているかチェック"""
        article_hash = self._get_article_hash(title, content)
        published = self._load_published_articles()
        
        return published.get(article_hash)
    
    def _record_published_article(self, title: str, content: str, entry_id: str, url: str):
        """投稿済み記事を記録"""
        article_hash = self._get_article_hash(title, content)
        published = self._load_published_articles()
        
        published[article_hash] = {
            "title": title,
            "entry_id": entry_id,
            "url": url,
            "published_at": datetime.now().isoformat(),
            "hash": article_hash
        }
        
        self._save_published_articles(published)
    
    def _build_atom_xml(self, metadata: ArticleMetadata) -> str:
        """Atom XML の生成"""
        root = ET.Element('entry')
        root.set('xmlns', 'http://www.w3.org/2005/Atom')
        
        # タイトル
        title_elem = ET.SubElement(root, 'title')
        title_elem.text = metadata.title
        
        # 本文（Markdown）
        content_elem = ET.SubElement(root, 'content')
        content_elem.set('type', 'text/x-markdown')
        content_elem.text = metadata.content
        
        # 下書きステータス
        draft_elem = ET.SubElement(root, 'app:control')
        draft_elem.set('xmlns:app', 'http://www.w3.org/2007/app')
        draft_status = ET.SubElement(draft_elem, 'app:draft')
        draft_status.text = 'yes' if metadata.draft else 'no'
        
        # カテゴリ
        if metadata.categories:
            for category in metadata.categories:
                cat_elem = ET.SubElement(root, 'category')
                cat_elem.set('term', category)
        
        return ET.tostring(root, encoding='unicode')
    
    def publish(self, file_path: Path, mode: str = 'draft') -> Tuple[bool, str, str, Optional[ArticleMetadata]]:
        """
        記事を投稿

        Args:
            file_path: Markdownファイルパス
            mode: 'dry-run' | 'draft' | 'publish'

        Returns:
            (success, message, article_url, updated_metadata)
        """
        if not file_path.exists():
            return False, f"ファイルが見つかりません: {file_path}", "", None
        
        # Front Matterの解析
        metadata = self._parse_markdown_file(file_path)
        if not metadata:
            return False, "Front Matterの解析に失敗しました", "", None
        
        logger.info(f"記事を投稿します: {metadata.title}")
        logger.info(f"モード: {mode}")
        
        # dry-run の場合は検証のみ（重複チェックなし）
        if mode == 'dry-run' or self.dry_run:
            logger.info("★ dry-run モードです。ブログへの書き込みは行いません。")
            return True, "dry-run: 検証成功", "", None
        
        # draft/publish の場合は重複チェック実施
        if mode in ['draft', 'publish']:
            logger.info("重複チェック中...")
            should_proceed, error_msg = check_duplicate_before_publish(metadata.title, metadata.content)
            if not should_proceed:
                logger.error(error_msg)
                return False, error_msg, "", None
            
            logger.info("✅ 重複チェック完了。投稿を続行します。")
            
            metadata.draft = (mode == 'draft')
            
            # 接続確認（GET）
            success, msg = self._verify_connection()
            if not success:
                return False, f"接続確認失敗: {msg}", "", None
            
            # Atom XML生成
            atom_xml = self._build_atom_xml(metadata)
            logger.debug(f"生成されたXML:\n{atom_xml}")
            
            # API呼び出し（POST）
            success, message, url, entry_id = self._post_entry(atom_xml)
            if success:
                # entry_id と published_url を metadata に設定
                metadata.entry_id = entry_id
                metadata.published_url = url
                
                self._record_published_article(metadata.title, metadata.content, 
                                              entry_id or self._extract_entry_id(url), url)
                return True, message, url, metadata
            else:
                return False, message, "", None
        
        return False, f"不正なモード: {mode}", "", None
    
    def _verify_connection(self) -> Tuple[bool, str]:
        """AtomPub APIへの接続確認（GETリクエスト）"""
        try:
            url = self._get_connection_url()
            response = self.session.get(
                url,
                auth=(self.hatena_id, self.api_key),
                timeout=10
            )
            
            if response.status_code == 200:
                logger.info("AtomPub APIへの接続確認: 成功")
                return True, "接続成功"
            elif response.status_code == 401:
                return False, "認証に失敗しました（APIキーが不正な可能性）"
            else:
                return False, f"HTTPエラー: {response.status_code}"
        except requests.exceptions.RequestException as e:
            return False, f"ネットワークエラー: {str(e)}"
    
    def _post_entry(self, atom_xml: str) -> Tuple[bool, str, str, Optional[str]]:
        """記事をAtomPub APIで投稿
        
        Returns:
            (success, message, article_url, entry_id)
        """
        try:
            url = self._get_connection_url()
            headers = {
                'Content-Type': 'application/atom+xml; type=entry'
            }
            
            response = self.session.post(
                url,
                data=atom_xml.encode('utf-8'),
                headers=headers,
                auth=(self.hatena_id, self.api_key),
                timeout=10
            )
            
            if response.status_code in [200, 201]:
                # レスポンス XML から entry_id と published_url を抽出
                try:
                    root = ET.fromstring(response.text)
                    # Atom 名前空間
                    ns = {'atom': 'http://www.w3.org/2005/Atom'}
                    
                    # entry_id: rel="edit" リンクから取得
                    entry_id = None
                    published_url = None
                    
                    for link in root.findall('atom:link', ns):
                        rel = link.get('rel')
                        href = link.get('href')
                        if rel == 'edit' and href:
                            # https://blog.hatena.ne.jp/hatena_id/blog.hatenablog.com/atom/entry/12345
                            # から 12345 を抽出
                            entry_id = href.rstrip('/').split('/')[-1]
                        elif rel == 'alternate' and href:
                            published_url = href
                    
                    if entry_id and published_url:
                        logger.info(f"記事投稿成功: entry_id={entry_id}")
                        logger.info(f"公開URL: {published_url}")
                        return True, "投稿成功", published_url, entry_id
                    elif published_url:
                        logger.info(f"記事投稿成功: {published_url}")
                        return True, "投稿成功", published_url, None
                except Exception as e:
                    logger.warning(f"レスポンス解析エラー: {e}")
                
                # URLが取得できなかった場合
                return True, "投稿成功（URL確認不可）", "", None
            elif response.status_code == 401:
                return False, "認証に失敗しました", "", None
            elif response.status_code == 400:
                return False, f"リクエスト形式エラー: {response.text}", "", None
            else:
                return False, f"HTTPエラー {response.status_code}: {response.text}", "", None
        except requests.exceptions.RequestException as e:
            return False, f"ネットワークエラー: {str(e)}", "", None
    
    def _extract_entry_id(self, url: str) -> str:
        """URLからentry IDを抽出"""
        if url:
            # https://spresense.hatenablog.com/entry/12345678 形式
            parts = url.rstrip('/').split('/')
            if len(parts) > 0:
                return parts[-1]
        return f"unknown_{datetime.now().timestamp()}"
    
    def _parse_markdown_file(self, file_path: Path) -> Optional[ArticleMetadata]:
        """Markdownファイルの解析"""
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Front Matter の抽出
        if not content.startswith('---'):
            logger.error("Front Matterが見つかりません")
            return None
        
        try:
            parts = content.split('---', 2)
            if len(parts) < 3:
                logger.error("Front Matterの形式が不正です")
                return None
            
            front_matter_str = parts[1].strip()
            body = parts[2].strip()
            
            front_matter = yaml.safe_load(front_matter_str)
            
            metadata = ArticleMetadata(
                title=front_matter.get('title', 'Untitled'),
                categories=front_matter.get('categories', []),
                draft=front_matter.get('draft', True),
                content=body,
                entry_id=front_matter.get('entry_id'),
                published_url=front_matter.get('published_url')
            )
            
            return metadata
        except Exception as e:
            logger.error(f"Front Matterの解析エラー: {e}")
            return None


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description='はてなブログへ記事を投稿します'
    )
    parser.add_argument(
        'file',
        help='投稿するMarkdownファイルパス'
    )
    parser.add_argument(
        '--mode',
        choices=['dry-run', 'draft', 'publish'],
        default='dry-run',
        help='実行モード（デフォルト: dry-run）'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='dry-run モードを有効化（書き込みを実行しない）'
    )
    
    args = parser.parse_args()
    
    # 認証情報の確認
    hatena_id = os.getenv('HATENA_ID')
    hatena_api_key = os.getenv('HATENA_API_KEY')
    hatena_blog_id = os.getenv('HATENA_BLOG_ID', 'spresense.hatenablog.com')
    
    # セキュリティ: API キーの実値はログに出力しない
    logger.info(f"HATENA_ID: {'***' if hatena_id else 'NOT SET'}")
    logger.info(f"HATENA_API_KEY: {'***' if hatena_api_key else 'NOT SET'} (len={len(hatena_api_key or '')})")
    logger.info(f"HATENA_BLOG_ID: {hatena_blog_id!r}")
    
    if not hatena_id or not hatena_api_key:
        logger.error("環境変数 HATENA_ID, HATENA_API_KEY が設定されていません")
        sys.exit(1)
    
    # クライアント初期化
    dry_run = args.dry_run or (args.mode == 'dry-run')
    client = HatenaAPIClient(hatena_id, hatena_blog_id, hatena_api_key, dry_run=dry_run)
    
    # 投稿実行
    file_path = Path(args.file)
    success, message, url, metadata = client.publish(file_path, mode=args.mode)
    
    logger.info(message)
    if url:
        logger.info(f"記事URL: {url}")
    
    # JSON 出力（CI/CD 用）
    output = {
        "success": success,
        "message": message,
        "url": url,
        "entry_id": metadata.entry_id if metadata else None,
        "published_url": metadata.published_url if metadata else None
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    
    # メタデータをファイルに保存（Artifacts用）
    if success and metadata and args.mode in ['draft', 'publish']:
        try:
            artifacts_dir = Path.home() / ".blog_automation" / "artifacts"
            artifacts_dir.mkdir(parents=True, exist_ok=True)
            
            # Markdown形式でメタデータを保存
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            metadata_file = artifacts_dir / f"article_metadata_{timestamp}.md"
            
            with open(metadata_file, 'w', encoding='utf-8') as f:
                f.write("# 記事投稿メタデータ\n\n")
                f.write(f"- **タイトル**: {metadata.title}\n")
                f.write(f"- **投稿日時**: {timestamp}\n")
                if metadata.entry_id:
                    f.write(f"- **entry_id**: {metadata.entry_id}\n")
                if metadata.published_url:
                    f.write(f"- **published_url**: {metadata.published_url}\n")
                f.write(f"- **下書き**: {metadata.draft}\n")
                if metadata.categories:
                    f.write(f"- **カテゴリ**: {', '.join(metadata.categories)}\n")
            
            logger.info(f"メタデータを保存: {metadata_file}")
            
            # 公開記事の場合のみMarkdownファイルを保存（下書き記事の本文は公開Artifactsに含めない）
            if not metadata.draft and metadata.entry_id and metadata.published_url:
                article_md_file = artifacts_dir / f"article_with_frontmatter_{timestamp}.md"
                with open(article_md_file, 'w', encoding='utf-8') as f:
                    # YAML Front Matter
                    f.write("---\n")
                    f.write(f"title: {metadata.title!r}\n")
                    if metadata.categories:
                        categories_str = "[" + ", ".join(f'"{c}"' for c in metadata.categories) + "]"
                        f.write(f"categories: {categories_str}\n")
                    f.write(f"draft: {str(metadata.draft).lower()}\n")
                    f.write(f"entry_id: {metadata.entry_id!r}\n")
                    f.write(f"published_url: {metadata.published_url!r}\n")
                    f.write("---\n\n")
                    # 本文
                    f.write(metadata.content)
                
                logger.info(f"投稿後Markdownを保存: {article_md_file}")
        except Exception as e:
            logger.warning(f"メタデータの保存に失敗: {e}")
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
