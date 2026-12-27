#!/usr/bin/env python3
"""
移行済みブログ記事の自動検査モジュール

機能:
- Livedoor/はてなブログの記事 HTML を取得
- 本文、タイトル、画像、リンク、コード等を抽出
- 差異を検查
"""

import logging
import re
from dataclasses import dataclass, field, asdict
from typing import Optional, Dict, List, Tuple, Set
from urllib.parse import urljoin, urlparse
from datetime import datetime
import time

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    print(f"Error: Required package not found. {e}")
    print("Install dependencies with: pip install -r requirements.txt")
    exit(1)

logger = logging.getLogger(__name__)

# 再試行設定
MAX_RETRIES = 3
RETRY_DELAY = 1
TIMEOUT = 10

# 許可するドメイン
ALLOWED_DOMAINS = {
    'spresense.livedoor.blog',
    'spresense.hatenablog.com',
}


@dataclass
class Article:
    """記事情報"""
    url: str
    title: Optional[str] = None
    published_at: Optional[str] = None
    text: Optional[str] = None
    text_length: int = 0
    images: List[Dict] = field(default_factory=list)
    links: List[Dict] = field(default_factory=list)
    code_blocks: List[Dict] = field(default_factory=list)
    styles: List[Dict] = field(default_factory=list)
    iframes: List[Dict] = field(default_factory=list)


@dataclass
class IssueFinding:
    """問題候補"""
    issue_type: str  # e.g. 'title_diff', 'text_loss_candidate', 'image_missing'
    severity: str    # 'high', 'medium', 'low', 'info'
    detail: str
    old_reference: Optional[str] = None
    suggested_reference: Optional[str] = None


class ArticleFetcher:
    """ブログ記事の取得"""

    def __init__(self, timeout: int = TIMEOUT, max_retries: int = MAX_RETRIES):
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (compatible; Spresense Blog Inspection)',
        })

    def fetch(self, url: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        記事 URL から HTML を取得
        
        Returns:
            (success, html_content, error_message)
        """
        # ドメイン検証
        parsed = urlparse(url)
        if parsed.netloc not in ALLOWED_DOMAINS:
            return False, None, f"Domain not allowed: {parsed.netloc}"

        for attempt in range(self.max_retries):
            try:
                logger.debug(f"Fetching: {url} (attempt {attempt + 1}/{self.max_retries})")
                response = self.session.get(url, timeout=self.timeout, allow_redirects=True)
                
                # ステータスコード確認
                if response.status_code == 404:
                    return False, None, "404 Not Found"
                if response.status_code == 410:
                    return False, None, "410 Gone"
                if response.status_code == 403:
                    return False, None, "403 Forbidden"
                if response.status_code == 429:
                    return False, None, "429 Too Many Requests"
                if response.status_code >= 500:
                    return False, None, f"5xx Server Error: {response.status_code}"
                
                response.raise_for_status()
                
                # リダイレクト先の確認
                if response.url != url:
                    logger.debug(f"Redirected to: {response.url}")
                    if 'login' in response.url.lower() or parsed.netloc not in response.url:
                        return False, None, "Redirected to login or different site"
                
                return True, response.text, None
                
            except requests.Timeout:
                logger.warning(f"Timeout fetching {url}")
                if attempt < self.max_retries - 1:
                    time.sleep(RETRY_DELAY)
            except requests.RequestException as e:
                logger.warning(f"Error fetching {url}: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(RETRY_DELAY)
        
        return False, None, f"Failed after {self.max_retries} retries"


class ArticleParser:
    """記事 HTML の解析"""

    def __init__(self):
        self.fetcher = ArticleFetcher()

    def parse_livedoor(self, html: str, url: str) -> Tuple[bool, Article, Optional[str]]:
        """
        Livedoor 記事を解析
        
        Returns:
            (success, article, error_message)
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            article = Article(url=url)
            
            # タイトル取得
            title_elem = soup.find('h1', class_='entry-title')
            if title_elem:
                article.title = title_elem.get_text(strip=True)
            else:
                # タイトルが見つからない場合は alt タグから試行
                og_title = soup.find('meta', property='og:title')
                if og_title:
                    article.title = og_title.get('content', '')
            
            # 公開日時
            date_elem = soup.find('span', class_='entry-date')
            if date_elem:
                article.published_at = date_elem.get_text(strip=True)
            
            # 本文領域を抽出（Livedoor の実際の構造: .main クラス）
            content_elem = soup.find('div', class_='main')
            if not content_elem:
                return False, article, "Could not find body element: .main class not found in HTML"
            
            # 本文のテキスト抽出（スクリプト、スタイル、コメント等を除外）
            self._remove_unwanted_elements(content_elem)
            
            # テキスト抽出
            article.text = content_elem.get_text(separator='\n', strip=True)
            article.text_length = len(article.text)
            
            # 画像、リンク、コード、スタイルを抽出
            self._extract_images(content_elem, article, url)
            self._extract_links(content_elem, article, url)
            self._extract_code_blocks(content_elem, article)
            self._extract_styles(content_elem, article)
            self._extract_iframes(content_elem, article)
            
            return True, article, None
            
        except Exception as e:
            logger.error(f"Error parsing Livedoor HTML: {e}")
            return False, Article(url=url), str(e)

    def parse_hatena(self, html: str, url: str) -> Tuple[bool, Article, Optional[str]]:
        """
        はてなブログ記事を解析
        
        Returns:
            (success, article, error_message)
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            article = Article(url=url)
            
            # タイトル取得
            title_elem = soup.find('h1', class_='entry-title')
            if title_elem:
                article.title = title_elem.get_text(strip=True)
            else:
                og_title = soup.find('meta', property='og:title')
                if og_title:
                    article.title = og_title.get('content', '')
            
            # 公開日時
            time_elem = soup.find('time', class_='entry-date')
            if time_elem:
                article.published_at = time_elem.get('datetime', '')
            
            # 本文領域を抽出（.entry-content が はてなブログ の標準）
            content_elem = soup.find('div', class_='entry-content')
            if not content_elem:
                # 代替案
                content_elem = soup.find('div', class_='hatenablog-entry-content')
            if not content_elem:
                return False, article, "Could not find .entry-content"
            
            # 本文のテキスト抽出
            self._remove_unwanted_elements(content_elem)
            
            article.text = content_elem.get_text(separator='\n', strip=True)
            article.text_length = len(article.text)
            
            # 画像、リンク、コード、スタイルを抽出
            self._extract_images(content_elem, article, url)
            self._extract_links(content_elem, article, url)
            self._extract_code_blocks(content_elem, article)
            self._extract_styles(content_elem, article)
            self._extract_iframes(content_elem, article)
            
            return True, article, None
            
        except Exception as e:
            logger.error(f"Error parsing Hatena HTML: {e}")
            return False, Article(url=url), str(e)

    def _remove_unwanted_elements(self, element):
        """本文から除外すべき要素を削除"""
        # スクリプト、スタイル、コメント等
        for tag in element.find_all(['script', 'style', 'noscript', 'meta', 'link']):
            tag.decompose()
        
        # ナビゲーション、ヘッダー、フッター等
        for cls in ['sidebar', 'related', 'comments', 'footer', 'header', 'navigation',
                     'breadcrumb', 'pagination', 'ad', 'advertisement']:
            for elem in element.find_all(class_=re.compile(cls, re.IGNORECASE)):
                elem.decompose()

    def _extract_images(self, element, article: Article, base_url: str):
        """画像を抽出"""
        # 旧ブログサーバーのドメイン（livedoor.blogimg.jp を追加）
        legacy_image_hosts = [
            'livedoor-image.cdn.jp',
            'livedoor-blog-img.cdn.jp',
            'livedoor.blogimg.jp',
            'blog-imgs-*.cdn.jp',
        ]
        
        for img in element.find_all('img'):
            src = img.get('src', '')
            if not src:
                continue
            
            # 相対 URL を絶対 URL に変換
            absolute_url = urljoin(base_url, src)
            
            # srcset がある場合も確認
            srcset = img.get('srcset', '')
            
            # 旧サーバーかどうか判定
            is_legacy = any(host.replace('*.', '') in absolute_url for host in legacy_image_hosts)
            
            article.images.append({
                'src': absolute_url,
                'alt': img.get('alt', ''),
                'srcset': srcset,
                'loading': img.get('loading', ''),
                'is_legacy': is_legacy,
            })

    def _extract_links(self, element, article: Article, base_url: str):
        """リンクを抽出"""
        for a in element.find_all('a', href=True):
            href = a.get('href', '')
            if not href or href.startswith('#'):
                # アンカーのみ
                continue
            
            absolute_url = urljoin(base_url, href)
            
            article.links.append({
                'href': absolute_url,
                'text': a.get_text(strip=True)[:100],  # 最初の 100 文字
                'is_internal_livedoor': 'spresense.livedoor.blog' in absolute_url,
                'is_internal_hatena': 'spresense.hatenablog.com' in absolute_url,
            })

    def _extract_code_blocks(self, element, article: Article):
        """コードブロック（pre/code）を抽出"""
        # <pre> タグ
        for pre in element.find_all('pre'):
            code = pre.get_text()
            article.code_blocks.append({
                'type': 'pre',
                'line_count': len(code.split('\n')),
                'char_count': len(code),
            })
        
        # <code> タグ（インライン）
        for code in element.find_all('code'):
            # pre に含まれないもの
            if not code.find_parent('pre'):
                article.code_blocks.append({
                    'type': 'inline',
                    'char_count': len(code.get_text()),
                })

    def _extract_styles(self, element, article: Article):
        """スタイル属性を抽出（文字色など）"""
        for tag in element.find_all(style=True):
            style = tag.get('style', '')
            
            # 色指定を検出
            if 'color' in style.lower():
                # RGB または HEX での色値を抽出
                color_value = self._extract_color_value(style)
                is_white_or_light = self._is_white_or_light_color(color_value)
                
                article.styles.append({
                    'element': tag.name,
                    'style': style,
                    'text_sample': tag.get_text(strip=True)[:50],
                    'color_value': color_value,
                    'is_white_or_light': is_white_or_light,
                })
    
    def _extract_color_value(self, style: str) -> Optional[str]:
        """style 属性から color 値を抽出"""
        import re
        # color: #fff; color: rgb(255, 255, 255); color: white; などを検出
        match = re.search(r'color\s*:\s*([^;]+)', style, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return None
    
    def _is_white_or_light_color(self, color_value: Optional[str]) -> bool:
        """白または白に近い色かどうか判定"""
        if not color_value:
            return False
        
        import re
        
        # 色キーワード
        if color_value.lower() in ['white', 'snow', 'ivory', 'ghostwhite']:
            return True
        
        # 16 進数 RGB (#fff, #ffffff など) - 6 桁を先に試す
        hex_match = re.match(r'#([0-9a-f]{6})$', color_value.lower())
        if hex_match:
            hex_color = hex_match.group(1)
            r = int(hex_color[0:2], 16)
            g = int(hex_color[2:4], 16)
            b = int(hex_color[4:6], 16)
            # 白に近いか判定（各値が 220 以上なら白に近い）
            return r >= 220 and g >= 220 and b >= 220
        
        # 3 桁の hex 色
        hex_match = re.match(r'#([0-9a-f]{3})$', color_value.lower())
        if hex_match:
            hex_color = hex_match.group(1)
            # 3 桁の場合は 6 桁に展開
            hex_color = ''.join([c*2 for c in hex_color])
            r = int(hex_color[0:2], 16)
            g = int(hex_color[2:4], 16)
            b = int(hex_color[4:6], 16)
            # 白に近いか判定（各値が 220 以上なら白に近い）
            return r >= 220 and g >= 220 and b >= 220
        
        # RGB 形式 (rgb(255, 255, 255))
        rgb_match = re.match(r'rgb\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', color_value)
        if rgb_match:
            r, g, b = int(rgb_match.group(1)), int(rgb_match.group(2)), int(rgb_match.group(3))
            # 各値が 220 以上なら白に近い
            return r >= 220 and g >= 220 and b >= 220
        
        # RGBA 形式も対応
        rgba_match = re.match(r'rgba\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)', color_value)
        if rgba_match:
            r, g, b, a = int(rgba_match.group(1)), int(rgba_match.group(2)), int(rgba_match.group(3)), float(rgba_match.group(4))
            # アルファ値が 0 に近い場合は透明扱い
            if a < 0.1:
                return False
            # 各値が 220 以上なら白に近い
            return r >= 220 and g >= 220 and b >= 220
        
        return False

    def _extract_iframes(self, element, article: Article):
        """iframe を抽出"""
        for iframe in element.find_all('iframe'):
            src = iframe.get('src', '')
            article.iframes.append({
                'src': src,
            })

    def fetch_and_parse(self, url: str, is_livedoor: bool = True) -> Tuple[bool, Article, Optional[str]]:
        """
        URL から記事を取得・解析
        
        Returns:
            (success, article, error_message)
        """
        success, html, error = self.fetcher.fetch(url)
        if not success:
            return False, Article(url=url), error
        
        if is_livedoor:
            return self.parse_livedoor(html, url)
        else:
            return self.parse_hatena(html, url)


class ArticleInspector:
    """移行済み記事の検査"""

    def __init__(self, url_mapping: Dict):
        """
        Args:
            url_mapping: Phase 3 の article-url-mapping.json を読み込んだ dict
        """
        self.url_mapping = url_mapping
        self.parser = ArticleParser()

    def inspect_pair(self, old_article: Article, new_article: Article, 
                    old_url: str, new_url: str) -> Tuple[str, List[IssueFinding]]:
        """
        記事ペアを検査
        
        Returns:
            (overall_status, issues)
            overall_status: 'no_issue_detected', 'needs_review', 'fetch_error', 'parse_error'
        """
        issues = []
        
        # 取得失敗チェック
        if old_article.text is None or new_article.text is None:
            if old_article.text is None and new_article.text is None:
                return 'fetch_error', []
            if old_article.text is None:
                issues.append(IssueFinding(
                    issue_type='old_article_fetch_error',
                    severity='high',
                    detail='Old Livedoor article could not be fetched'
                ))
            if new_article.text is None:
                issues.append(IssueFinding(
                    issue_type='new_article_fetch_error',
                    severity='high',
                    detail='New Hatena article could not be fetched'
                ))
            return 'fetch_error', issues
        
        # タイトル比較
        self._check_title(old_article, new_article, issues)
        
        # 公開日時比較
        self._check_published_at(old_article, new_article, issues)
        
        # テキスト比較
        self._check_text(old_article, new_article, issues)
        
        # 画像比較
        self._check_images(old_article, new_article, issues)
        
        # リンク比較
        self._check_links(old_article, new_article, issues)
        
        # コード比較（内容を含む）
        self._check_code(old_article, new_article, issues)
        
        # スタイル（文字色）チェック
        self._check_styles(old_article, new_article, issues)
        
        # iframe チェック
        self._check_iframes(old_article, new_article, issues)
        
        # 総合判定
        if not issues:
            return 'no_issue_detected', []
        else:
            # 重大度の高い問題がある場合は needs_review
            return 'needs_review', issues

    def _check_title(self, old: Article, new: Article, issues: List[IssueFinding]):
        """タイトル比較"""
        if not old.title or not new.title:
            return
        
        if old.title.strip() != new.title.strip():
            issues.append(IssueFinding(
                issue_type='title_diff',
                severity='medium',
                detail=f"Title differs: '{old.title[:50]}' vs '{new.title[:50]}'",
                old_reference=old.title,
                suggested_reference=new.title,
            ))

    def _check_published_at(self, old: Article, new: Article, issues: List[IssueFinding]):
        """公開日時比較"""
        if not old.published_at or not new.published_at:
            return
        
        # ISO 8601 形式の日時を比較（時刻部分は無視して日付のみ比較）
        old_date = old.published_at.split('T')[0] if 'T' in old.published_at else old.published_at[:10]
        new_date = new.published_at.split('T')[0] if 'T' in new.published_at else new.published_at[:10]
        
        if old_date != new_date:
            issues.append(IssueFinding(
                issue_type='published_at_diff',
                severity='medium',
                detail=f"Publication date differs: {old_date} vs {new_date}",
                old_reference=old.published_at,
                suggested_reference=new.published_at,
            ))

    def _check_text(self, old: Article, new: Article, issues: List[IssueFinding]):
        """本文比較"""
        if old.text_length == 0 or new.text_length == 0:
            return
        
        ratio = new.text_length / old.text_length if old.text_length > 0 else 0
        
        # 本文が大幅に減少した場合
        if ratio < 0.8:  # 80% 未満
            issues.append(IssueFinding(
                issue_type='text_loss_candidate',
                severity='high',
                detail=f"Text significantly shorter: {old.text_length} → {new.text_length} chars ({ratio*100:.1f}%)"
            ))
        
        # テキスト完全一致チェック
        if old.text.strip() == new.text.strip():
            # OK
            pass
        elif ratio < 0.95:
            # 本文に差異がある場合は詳細確認
            issues.append(IssueFinding(
                issue_type='text_diff',
                severity='medium',
                detail=f"Text content differs ({ratio*100:.1f}% of original length)"
            ))

    def _check_images(self, old: Article, new: Article, issues: List[IssueFinding]):
        """画像比較"""
        old_count = len(old.images)
        new_count = len(new.images)
        
        # 画像数が減少した場合
        if old_count > 0 and new_count < old_count:
            issues.append(IssueFinding(
                issue_type='image_missing_candidate',
                severity='high',
                detail=f"Image count reduced: {old_count} → {new_count}",
            ))
        
        # Livedoor 画像サーバーへの参照が残っている場合（is_legacy フラグ または URL検査）
        livedoor_images = []
        for img in new.images:
            # is_legacy フラグがあれば確認
            if img.get('is_legacy'):
                livedoor_images.append(img)
            # フラグがない場合は URL検査
            elif 'livedoor.jp' in img.get('src', '') or 'livedoor.blogimg.jp' in img.get('src', ''):
                livedoor_images.append(img)
        
        if livedoor_images:
            issues.append(IssueFinding(
                issue_type='legacy_image_host',
                severity='medium',
                detail=f"{len(livedoor_images)} images still reference Livedoor servers",
                old_reference=livedoor_images[0].get('src') if livedoor_images else None,
            ))

    def _check_links(self, old: Article, new: Article, issues: List[IssueFinding]):
        """リンク比較"""
        # 新記事内の Livedoor 内部リンク
        livedoor_links = [link for link in new.links if link['is_internal_livedoor']]
        if livedoor_links:
            issues.append(IssueFinding(
                issue_type='legacy_internal_link',
                severity='high',
                detail=f"{len(livedoor_links)} internal links still point to old Livedoor blog",
                old_reference=livedoor_links[0]['href'] if livedoor_links else None,
            ))

    def _check_code(self, old: Article, new: Article, issues: List[IssueFinding]):
        """コードブロック比較（内容も検査）"""
        old_blocks = len(old.code_blocks)
        new_blocks = len(new.code_blocks)
        
        if old_blocks > 0 and new_blocks < old_blocks:
            issues.append(IssueFinding(
                issue_type='code_missing_candidate',
                severity='high',
                detail=f"Code blocks reduced or missing: {old_blocks} → {new_blocks}",
            ))
        
        # コード行数の大幅な減少
        old_lines = sum(b.get('line_count', 0) for b in old.code_blocks)
        new_lines = sum(b.get('line_count', 0) for b in new.code_blocks)
        
        if old_lines > 0 and new_lines < old_lines * 0.8:
            issues.append(IssueFinding(
                issue_type='code_loss_candidate',
                severity='high',
                detail=f"Code line count reduced: {old_lines} → {new_lines} lines ({new_lines/old_lines*100:.1f}%)",
            ))
        
        # コード文字数の大幅な減少（内容の差異を検出）
        old_chars = sum(b.get('char_count', 0) for b in old.code_blocks)
        new_chars = sum(b.get('char_count', 0) for b in new.code_blocks)
        
        if old_chars > 0 and new_chars < old_chars * 0.8:
            issues.append(IssueFinding(
                issue_type='code_content_diff',
                severity='medium',
                detail=f"Code content may differ: {old_chars} → {new_chars} chars ({new_chars/old_chars*100:.1f}%)",
            ))

    def _check_styles(self, old: Article, new: Article, issues: List[IssueFinding]):
        """スタイル（文字色等）チェック"""
        # 旧記事にスタイルがあるが新記事にない場合
        if old.styles and not new.styles:
            issues.append(IssueFinding(
                issue_type='style_loss_candidate',
                severity='low',
                detail=f"Style attributes may have been lost (old: {len(old.styles)} instances)"
            ))
        
        # 新記事に白または白に近い文字色がある場合
        if new.styles:
            white_colors = [s for s in new.styles if s.get('is_white_or_light')]
            if white_colors:
                # 背景色が明確でない場合は要目視確認
                detail_parts = []
                for style in white_colors[:3]:  # 最初の 3 個まで表示
                    detail_parts.append(f"color: {style.get('color_value', 'unknown')} in <{style['element']}>")
                
                issues.append(IssueFinding(
                    issue_type='white_text_detected',
                    severity='medium',
                    detail=f"White or near-white text color detected (needs visual confirmation): {'; '.join(detail_parts)}. Background color status is unclear.",
                    suggested_reference="Check background color for contrast and readability."
                ))

    def _check_iframes(self, old: Article, new: Article, issues: List[IssueFinding]):
        """iframe チェック"""
        # 旧記事にいくつかある richlink.blogsys.jp 等への参照
        old_legacy_iframes = [i for i in old.iframes if 'richlink.blogsys.jp' in i.get('src', '')]
        new_legacy_iframes = [i for i in new.iframes if 'richlink.blogsys.jp' in i.get('src', '')]
        
        if old_legacy_iframes and new_legacy_iframes:
            issues.append(IssueFinding(
                issue_type='legacy_embed',
                severity='medium',
                detail=f"Legacy embedded content still present: {len(new_legacy_iframes)} instances",
                old_reference=new_legacy_iframes[0].get('src', '') if new_legacy_iframes else None,
            ))
        elif old_legacy_iframes and not new_legacy_iframes:
            # 削除されている場合は OK
            pass
