#!/usr/bin/env python3
"""
Markdown Front Matter パーサー（共通化モジュール）

用途:
- Markdown ファイルの Front Matter を正確に解析
- published_url と entry_id を取得
- 記事本文の YAML や コードブロックを解析対象外にする
"""

import logging
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass

try:
    import yaml
except ImportError as e:
    print(f"Error: Required package not found. {e}")
    print("Install dependencies with: pip install -r requirements.txt")
    exit(1)

logger = logging.getLogger(__name__)


@dataclass
class FrontMatter:
    """Front Matter データ"""
    title: Optional[str] = None
    categories: list = None
    draft: bool = True
    entry_id: Optional[str] = None
    published_url: Optional[str] = None
    raw: Optional[dict] = None


def parse_front_matter(file_path: Path) -> Tuple[bool, Optional[FrontMatter], Optional[str]]:
    """
    Markdown ファイルから Front Matter を解析
    
    Args:
        file_path: Markdown ファイルのパス
    
    Returns:
        (success, front_matter, error_message)
        - success: 成功時 True
        - front_matter: 解析されたFront Matter
        - error_message: エラーメッセージ（成功時は None）
    
    仕様:
    - Markdown の先頭 "---" ～ "---" までをFront Matterと見なす
    - 記事本文中の YAML やコードブロックは解析対象外
    - 記事本文中の published_url や entry_id は無視
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Front Matter が存在するか確認
        if not content.startswith('---\n'):
            error_msg = "Front Matter が見つかりません（'---' で始まる行がありません）"
            logger.error(error_msg)
            return False, None, error_msg
        
        # Front Matter を抽出（最初の --- から次の --- までのみ）
        try:
            parts = content.split('---\n', 2)
            if len(parts) < 3:
                error_msg = "Front Matter の形式が不正です（閉じる '---' がありません）"
                logger.error(error_msg)
                return False, None, error_msg
            
            # parts[0] は最初の '---' の前（通常は空）
            # parts[1] は Front Matter の内容
            # parts[2] は記事本文
            front_matter_str = parts[1].strip()
            
            # YAML をパース
            front_matter_data = yaml.safe_load(front_matter_str)
            
            if not isinstance(front_matter_data, dict):
                error_msg = "Front Matter が辞書形式ではありません"
                logger.error(error_msg)
                return False, None, error_msg
            
            # Front Matter オブジェクトを構築
            front_matter = FrontMatter(
                title=front_matter_data.get('title'),
                categories=front_matter_data.get('categories', []),
                draft=front_matter_data.get('draft', True),
                entry_id=front_matter_data.get('entry_id'),
                published_url=front_matter_data.get('published_url'),
                raw=front_matter_data
            )
            
            return True, front_matter, None
        
        except yaml.YAMLError as e:
            error_msg = f"Front Matter の YAML 解析エラー: {e}"
            logger.error(error_msg)
            return False, None, error_msg
    
    except IOError as e:
        error_msg = f"ファイルの読み込みエラー: {e}"
        logger.error(error_msg)
        return False, None, error_msg
    except Exception as e:
        error_msg = f"予期しないエラー: {e}"
        logger.error(error_msg)
        return False, None, error_msg


def validate_published_url(url: Optional[str]) -> Tuple[bool, Optional[str]]:
    """
    published_url の形式を検証
    
    Args:
        url: published_url
    
    Returns:
        (is_valid, error_message)
        - is_valid: 妥当な形式なら True
        - error_message: エラーメッセージ（妥当なら None）
    """
    if not url:
        return False, "published_url が設定されていません"
    
    # URL の最小限の検証
    if not isinstance(url, str):
        return False, f"published_url は文字列でなければなりません（実際: {type(url).__name__}）"
    
    if not url.startswith('https://'):
        return False, f"published_url は https:// で始まる必要があります（実際: {url}）"
    
    # はてなブログのURL形式を簡易検証
    # 例: https://spresense.hatenablog.com/entry/2026/12/04/232701
    if '/entry/' not in url:
        return False, f"published_url の形式が無効です（'/entry/' が含まれていません）: {url}"
    
    return True, None


def get_published_url(file_path: Path) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Markdown ファイルから published_url を取得（バリデーション付き）
    
    Args:
        file_path: Markdown ファイルのパス
    
    Returns:
        (success, published_url, error_message)
    """
    success, front_matter, error_msg = parse_front_matter(file_path)
    
    if not success:
        return False, None, error_msg
    
    if not front_matter.published_url:
        error_msg = "Front Matter に published_url が設定されていません"
        logger.error(error_msg)
        return False, None, error_msg
    
    # published_url を検証
    is_valid, validation_error = validate_published_url(front_matter.published_url)
    if not is_valid:
        logger.error(validation_error)
        return False, None, validation_error
    
    return True, front_matter.published_url, None


def get_entry_id(file_path: Path) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Markdown ファイルから entry_id を取得
    
    Args:
        file_path: Markdown ファイルのパス
    
    Returns:
        (success, entry_id, error_message)
    """
    success, front_matter, error_msg = parse_front_matter(file_path)
    
    if not success:
        return False, None, error_msg
    
    # entry_id は存在しない可能性がある（null でも良い）
    return True, front_matter.entry_id, None
