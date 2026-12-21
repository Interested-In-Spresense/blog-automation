#!/usr/bin/env python3
"""
はてなブログ AtomPub API を使用して既存記事を更新するスクリプト

機能:
- Markdownファイルの読み込みと YAML Front Matterの解析
- 既存記事の取得（GET）
- 記事IDとURLの確認
- 既存記事の更新（PUT）
- 更新前のバックアップと差分表示
- Dry-run モード
"""

import os
import sys
import json
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Tuple
from dataclasses import dataclass
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import difflib

try:
    import yaml
    import requests
    from article_parser import parse_front_matter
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

    API_BASE = "https://blog.hatena.ne.jp"
    
    def __init__(self, hatena_id: str, blog_id: str, api_key: str, dry_run: bool = True):
        """初期化
        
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
        
        # バックアップディレクトリ
        self.backup_dir = Path.home() / ".blog_automation" / "backups"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
    
    def _get_connection_url(self) -> str:
        """AtomPub APIの接続URL"""
        return f"{self.API_BASE}/{self.hatena_id}/{self.blog_id}/atom/entry"
    
    def _get_entry_url(self, entry_id: str) -> str:
        """特定の記事のURL"""
        return f"{self._get_connection_url()}/{entry_id}"
    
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
        
        # 下書きステータス（更新時は公開状態を維持する必要がある）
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
    
    def _parse_markdown_file(self, file_path: Path) -> Optional[ArticleMetadata]:
        """Markdownファイルの解析"""
        # article_parser を使用して Front Matter を解析
        success, front_matter, error_msg = parse_front_matter(file_path)
        
        if not success:
            logger.error(f"Front Matterの解析エラー: {error_msg}")
            return None
        
        # 記事本文を取得
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        try:
            parts = content.split('---\n', 2)
            if len(parts) < 3:
                logger.error("Front Matterの形式が不正です")
                return None
            
            body = parts[2].strip()
            
            metadata = ArticleMetadata(
                title=front_matter.title or 'Untitled',
                categories=front_matter.categories or [],
                draft=front_matter.draft,
                content=body,
                entry_id=front_matter.entry_id,
                published_url=front_matter.published_url
            )
            
            return metadata
        except Exception as e:
            logger.error(f"ファイル解析エラー: {e}")
            return None
    
    def _get_entry(self, entry_id: str) -> Tuple[bool, str, Optional[ArticleMetadata], Optional[str]]:
        """記事をGETで取得
        
        Returns:
            (success, message, metadata, raw_xml)
        """
        try:
            url = self._get_entry_url(entry_id)
            response = self.session.get(
                url,
                auth=(self.hatena_id, self.api_key),
                timeout=10
            )
            
            if response.status_code == 200:
                # Atom XML をパース
                metadata = self._parse_atom_response(response.text)
                if metadata:
                    logger.info(f"記事取得成功: {metadata.title}")
                    return True, "取得成功", metadata, response.text
                else:
                    return False, "レスポンス解析失敗", None, response.text
            elif response.status_code == 404:
                return False, f"記事が見つかりません (entry_id={entry_id})", None, None
            elif response.status_code == 401:
                return False, "認証に失敗しました", None, None
            else:
                return False, f"HTTPエラー {response.status_code}", None, None
        except requests.exceptions.RequestException as e:
            return False, f"ネットワークエラー: {str(e)}", None, None
    
    def _parse_atom_response(self, xml_text: str) -> Optional[ArticleMetadata]:
        """AtomPub APIレスポンスをパース"""
        try:
            root = ET.fromstring(xml_text)
            ns = {'atom': 'http://www.w3.org/2005/Atom', 'app': 'http://www.w3.org/2007/app'}
            
            # タイトル
            title_elem = root.find('atom:title', ns)
            title = title_elem.text if title_elem is not None else "Untitled"
            
            # 本文
            content_elem = root.find('atom:content', ns)
            content = content_elem.text if content_elem is not None else ""
            
            # カテゴリ
            categories = []
            for cat in root.findall('atom:category', ns):
                term = cat.get('term')
                if term:
                    categories.append(term)
            
            # 下書きステータス
            draft_elem = root.find('.//app:draft', ns)
            draft = draft_elem.text == 'yes' if draft_elem is not None else True
            
            metadata = ArticleMetadata(
                title=title,
                categories=categories,
                draft=draft,
                content=content
            )
            
            return metadata
        except Exception as e:
            logger.error(f"Atom XMLの解析エラー: {e}")
            return None
    
    def _backup_article(self, entry_id: str, xml_text: str) -> Tuple[bool, str]:
        """記事をバックアップ
        
        Returns:
            (success, message)
        """
        try:
            backup_file = self.backup_dir / f"entry_{entry_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xml"
            with open(backup_file, 'w', encoding='utf-8') as f:
                f.write(xml_text)
            logger.info(f"バックアップ保存: {backup_file}")
            return True, f"バックアップ保存成功: {backup_file}"
        except Exception as e:
            logger.error(f"バックアップ保存失敗: {e}")
            return False, f"バックアップ保存失敗: {str(e)}"
    
    def _show_diff(self, before_content: str, after_content: str):
        """更新前後の差分を表示"""
        before_lines = before_content.splitlines(keepends=True)
        after_lines = after_content.splitlines(keepends=True)
        
        diff = difflib.unified_diff(before_lines, after_lines, fromfile='更新前', tofile='更新後')
        diff_text = ''.join(diff)
        
        if diff_text:
            logger.info("--- 差分 ---")
            logger.info(diff_text)
        else:
            logger.info("差分なし")
        
        return diff_text
    
    def _put_entry(self, entry_id: str, atom_xml: str) -> Tuple[bool, str]:
        """PUTで記事を更新
        
        Returns:
            (success, message)
        """
        try:
            url = self._get_entry_url(entry_id)
            headers = {
                'Content-Type': 'application/atom+xml; type=entry'
            }
            
            response = self.session.put(
                url,
                data=atom_xml.encode('utf-8'),
                headers=headers,
                auth=(self.hatena_id, self.api_key),
                timeout=10
            )
            
            if response.status_code in [200, 201]:
                logger.info("記事更新成功")
                return True, "更新成功"
            elif response.status_code == 401:
                return False, "認証に失敗しました"
            elif response.status_code == 403:
                return False, "更新権限がありません"
            elif response.status_code == 404:
                return False, f"記事が見つかりません (entry_id={entry_id})"
            else:
                return False, f"HTTPエラー {response.status_code}: {response.text}"
        except requests.exceptions.RequestException as e:
            return False, f"ネットワークエラー: {str(e)}"
    
    def update(self, file_path: Path, mode: str = 'dry-run') -> Tuple[bool, str]:
        """記事を更新
        
        Args:
            file_path: Markdownファイルパス
            mode: 'dry-run' | 'update-dry-run' | 'update'
              - dry-run: 新規投稿のための検証のみ
              - update-dry-run: 既存記事の更新内容確認（PUT実行なし）
              - update: 既存記事を実際に更新（PUT実行）
        
        Returns:
            (success, message)
        """
        if not file_path.exists():
            return False, f"ファイルが見つかりません: {file_path}"
        
        # Front Matterの解析
        metadata = self._parse_markdown_file(file_path)
        if not metadata:
            return False, "Front Matterの解析に失敗しました"
        
        if not metadata.entry_id:
            return False, "entry_id が設定されていません。先に投稿してから更新してください"
        
        logger.info(f"記事を更新します: {metadata.title}")
        logger.info(f"entry_id: {metadata.entry_id}")
        logger.info(f"モード: {mode}")
        
        # 既存記事を取得
        success, msg, existing_metadata, existing_xml = self._get_entry(metadata.entry_id)
        if not success:
            logger.error(f"❌ 対象記事が見つかりません。新規投稿へ切り替えることはできません。異常終了します。")
            return False, f"既存記事の取得失敗: {msg}"
        
        # 記事を確認
        if existing_metadata.title != metadata.title:
            logger.warning(f"⚠️ タイトルが異なります")
            logger.warning(f"  既存: {existing_metadata.title}")
            logger.warning(f"  新規: {metadata.title}")
        
        # 本文の差分を確認
        logger.info("--- 本文の差分 ---")
        diff_text = self._show_diff(existing_metadata.content, metadata.content)
        
        # 差分がない場合はスキップ
        if not diff_text.strip():
            return True, "差分がないため更新をスキップしました"
        
        # dry-run（新規投稿の検証）の場合は既存記事には関係ないため終了
        if mode == 'dry-run' or self.dry_run:
            logger.info("★ dry-run モードです。ブログへの書き込みは行いません。")
            return True, "dry-run: 検証成功"
        
        # update-dry-run（既存記事の更新内容確認）の場合はPUT実行なし
        if mode == 'update-dry-run':
            logger.info("★ update-dry-run モードです。ブログへの書き込みは行いません。")
            logger.info("差分を確認しました。実際に更新するには --mode update で実行してください。")
            return True, "update-dry-run: 更新内容確認完了（PUT実行なし）"
        
        # update（実際の更新）の場合
        if mode == 'update':
            # バックアップを取得して保存
            backup_success, backup_msg = self._backup_article(metadata.entry_id, existing_xml)
            if not backup_success:
                logger.error(f"⚠️ バックアップ保存に失敗しました。記事更新を中止します。")
                return False, f"バックアップ失敗: {backup_msg}"
            
            # 更新時は公開状態を維持する
            metadata.draft = existing_metadata.draft
            
            # Atom XML を生成
            atom_xml = self._build_atom_xml(metadata)
            
            # PUT リクエスト
            success, msg = self._put_entry(metadata.entry_id, atom_xml)
            if not success:
                return False, f"更新失敗: {msg}"
            
            # 更新後の記事を検証
            verify_success, verify_msg, updated_metadata, _ = self._get_entry(metadata.entry_id)
            if verify_success and updated_metadata:
                logger.info("更新内容を検証しました")
                return True, msg
            else:
                return False, f"更新後の検証失敗: {verify_msg}"
        
        return False, f"不正なモード: {mode}"


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description='はてなブログの既存記事を更新します'
    )
    parser.add_argument(
        'file',
        help='更新するMarkdownファイルパス'
    )
    parser.add_argument(
        '--mode',
        choices=['dry-run', 'update-dry-run', 'update'],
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
    
    logger.info(f"HATENA_ID: {'***' if hatena_id else 'NOT SET'}")
    logger.info(f"HATENA_API_KEY: {'***' if hatena_api_key else 'NOT SET'} (len={len(hatena_api_key or '')})")
    logger.info(f"HATENA_BLOG_ID: {hatena_blog_id!r}")
    
    if not hatena_id or not hatena_api_key:
        logger.error("環境変数 HATENA_ID, HATENA_API_KEY が設定されていません")
        sys.exit(1)
    
    # クライアント初期化
    dry_run = args.dry_run or (args.mode == 'dry-run')
    client = HatenaAPIClient(hatena_id, hatena_blog_id, hatena_api_key, dry_run=dry_run)
    
    # 更新実行
    file_path = Path(args.file)
    success, message = client.update(file_path, mode=args.mode)
    
    logger.info(message)
    
    # JSON 出力（CI/CD 用）
    output = {
        "success": success,
        "message": message
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    
    # メタデータをファイルに保存（Artifacts用）
    if success and args.mode in ['update-dry-run', 'update']:
        try:
            metadata = client._parse_markdown_file(file_path)
            if metadata:
                artifacts_dir = Path.home() / ".blog_automation" / "artifacts"
                artifacts_dir.mkdir(parents=True, exist_ok=True)
                
                # Markdown形式でメタデータを保存
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                metadata_file = artifacts_dir / f"update_metadata_{timestamp}.md"
                
                with open(metadata_file, 'w', encoding='utf-8') as f:
                    f.write("# 記事更新メタデータ\n\n")
                    f.write(f"- **タイトル**: {metadata.title}\n")
                    f.write(f"- **実行日時**: {timestamp}\n")
                    f.write(f"- **実行モード**: {args.mode}\n")
                    if metadata.entry_id:
                        f.write(f"- **entry_id**: {metadata.entry_id}\n")
                    if metadata.published_url:
                        f.write(f"- **published_url**: {metadata.published_url}\n")
                    f.write(f"- **下書き**: {metadata.draft}\n")
                    if metadata.categories:
                        f.write(f"- **カテゴリ**: {', '.join(metadata.categories)}\n")
                
                logger.info(f"メタデータを保存: {metadata_file}")
                
                # 更新後のMarkdownファイルを保存（YAML Front Matter反映版）
                # 下書き記事（非公開）の場合は本文を含めない
                if not metadata.draft:
                    updated_md_file = artifacts_dir / f"article_with_frontmatter_{timestamp}.md"
                    with open(updated_md_file, 'w', encoding='utf-8') as f:
                        # YAML Front Matter
                        f.write("---\n")
                        f.write(f"title: {metadata.title!r}\n")
                        if metadata.categories:
                            categories_str = "[" + ", ".join(f'"{c}"' for c in metadata.categories) + "]"
                            f.write(f"categories: {categories_str}\n")
                        f.write(f"draft: {str(metadata.draft).lower()}\n")
                        if metadata.entry_id:
                            f.write(f"entry_id: {metadata.entry_id!r}\n")
                        if metadata.published_url:
                            f.write(f"published_url: {metadata.published_url!r}\n")
                        f.write("---\n\n")
                        # 本文
                        f.write(metadata.content)
                    
                    logger.info(f"更新後Markdownを保存: {updated_md_file}")
        except Exception as e:
            logger.warning(f"メタデータの保存に失敗: {e}")
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
