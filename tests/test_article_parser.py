#!/usr/bin/env python3
"""
article_parser モジュールのテストコード

用途:
- Front Matter 解析（本文中の YAML を除外）
- published_url と entry_id の抽出
- published_url の形式検証
"""

import sys
import tempfile
from pathlib import Path
from unittest import TestCase

# sys.path に scripts ディレクトリを追加
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))

from article_parser import (
    parse_front_matter,
    validate_published_url,
    get_published_url,
    get_entry_id,
)


class TestFrontMatterParsing(TestCase):
    """Front Matter 解析のテスト"""
    
    def test_parse_valid_front_matter(self):
        """正常な Front Matter の解析"""
        markdown_content = """---
title: "テスト記事"
categories: ["テスト"]
draft: false
published_url: "https://spresense.hatenablog.com/entry/2026/12/04/232701"
entry_id: "4701232704"
---

## 記事本文

これは記事本文です。
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertTrue(success)
            self.assertIsNone(error)
            self.assertEqual(front_matter.title, "テスト記事")
            self.assertEqual(front_matter.draft, False)
            self.assertEqual(front_matter.published_url, "https://spresense.hatenablog.com/entry/2026/12/04/232701")
            self.assertEqual(front_matter.entry_id, "4701232704")
        finally:
            temp_file.unlink()
    
    def test_parse_front_matter_with_null_entry_id(self):
        """entry_id が null の場合"""
        markdown_content = """---
title: "テスト記事"
published_url: "https://spresense.hatenablog.com/entry/2026/12/04/232701"
entry_id: null
draft: false
---

## 記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertTrue(success)
            self.assertIsNone(front_matter.entry_id)
        finally:
            temp_file.unlink()
    
    def test_parse_front_matter_ignores_body_yaml(self):
        """【重要】記事本文中の YAML はFront Matter として解析されない"""
        markdown_content = """---
title: "新しい記事"
published_url: "https://spresense.hatenablog.com/entry/2026/12/05/080106"
entry_id: null
draft: false
---

## GitHub Actions から記事を更新する

既存記事を更新するために以下の Front Matter を設定します。

```yaml
entry_id: null
published_url: "https://spresense.hatenablog.com/entry/2026/12/03/052751"
```

上記は記事IDがまだ取得できていない場合の例です。
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertTrue(success)
            # 重要：本文中のpublished_url（052751）ではなく、
            # Front Matter の published_url（080106）が取得されること
            self.assertEqual(front_matter.published_url, "https://spresense.hatenablog.com/entry/2026/12/05/080106")
            # 本文中のentry_id（null）が重複して取得されていないことを確認
            self.assertIsNone(front_matter.entry_id)
        finally:
            temp_file.unlink()
    
    def test_parse_front_matter_ignores_code_block_yaml(self):
        """【重要】コードブロック内の YAML はFront Matter として解析されない"""
        markdown_content = """---
title: "サンプル記事"
published_url: "https://spresense.hatenablog.com/entry/2026/12/04/232701"
entry_id: "4701232704"
draft: false
---

## コード例

以下は Markdown の Front Matter 例です：

```
---
published_url: "https://wrong.example.com/entry/2026/12/01/120000"
entry_id: "9999999999"
---
```

正しい公開URL: https://spresense.hatenablog.com/entry/2026/12/04/232701
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertTrue(success)
            # コードブロック内の URL ではなく、Front Matter の URL が取得されること
            self.assertEqual(front_matter.published_url, "https://spresense.hatenablog.com/entry/2026/12/04/232701")
            self.assertEqual(front_matter.entry_id, "4701232704")
        finally:
            temp_file.unlink()
    
    def test_parse_front_matter_missing_dashes(self):
        """Front Matter が見つからない場合"""
        markdown_content = """# 記事タイトル

これは Front Matter なし の Markdown です。
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertFalse(success)
            self.assertIsNotNone(error)
            self.assertIn("Front Matter", error)
        finally:
            temp_file.unlink()
    
    def test_parse_invalid_yaml(self):
        """不正な YAML 形式"""
        markdown_content = """---
title: "テスト
  categories: ["不正"  # :がない
draft: false
---

記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, front_matter, error = parse_front_matter(temp_file)
            
            self.assertFalse(success)
            self.assertIsNotNone(error)
            self.assertIn("YAML", error)
        finally:
            temp_file.unlink()


class TestPublishedUrlValidation(TestCase):
    """published_url の形式検証のテスト"""
    
    def test_validate_valid_url(self):
        """正常な公開URL"""
        is_valid, error = validate_published_url(
            "https://spresense.hatenablog.com/entry/2026/12/04/232701"
        )
        self.assertTrue(is_valid)
        self.assertIsNone(error)
    
    def test_validate_missing_url(self):
        """URL が設定されていない"""
        is_valid, error = validate_published_url(None)
        self.assertFalse(is_valid)
        self.assertIsNotNone(error)
    
    def test_validate_http_url(self):
        """http（https以外）の URL"""
        is_valid, error = validate_published_url(
            "http://spresense.hatenablog.com/entry/2026/12/04/232701"
        )
        self.assertFalse(is_valid)
        self.assertIsNotNone(error)
        self.assertIn("https://", error)
    
    def test_validate_missing_entry_path(self):
        """/entry/ がない URL"""
        is_valid, error = validate_published_url(
            "https://spresense.hatenablog.com/2026/12/04/232701"
        )
        self.assertFalse(is_valid)
        self.assertIsNotNone(error)
        self.assertIn("/entry/", error)
    
    def test_validate_non_string_url(self):
        """URL が文字列でない"""
        is_valid, error = validate_published_url(12345)
        self.assertFalse(is_valid)
        self.assertIsNotNone(error)


class TestGetPublishedUrl(TestCase):
    """get_published_url 関数のテスト"""
    
    def test_get_valid_published_url(self):
        """正常な published_url の取得"""
        markdown_content = """---
title: "テスト"
published_url: "https://spresense.hatenablog.com/entry/2026/12/04/232701"
draft: false
---

記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, url, error = get_published_url(temp_file)
            
            self.assertTrue(success)
            self.assertEqual(url, "https://spresense.hatenablog.com/entry/2026/12/04/232701")
            self.assertIsNone(error)
        finally:
            temp_file.unlink()
    
    def test_get_missing_published_url(self):
        """published_url が設定されていない"""
        markdown_content = """---
title: "テスト"
draft: false
---

記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, url, error = get_published_url(temp_file)
            
            self.assertFalse(success)
            self.assertIsNone(url)
            self.assertIsNotNone(error)
        finally:
            temp_file.unlink()


class TestGetEntryId(TestCase):
    """get_entry_id 関数のテスト"""
    
    def test_get_entry_id_when_set(self):
        """entry_id が設定されている場合"""
        markdown_content = """---
title: "テスト"
entry_id: "4701232704"
---

記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, entry_id, error = get_entry_id(temp_file)
            
            self.assertTrue(success)
            self.assertEqual(entry_id, "4701232704")
            self.assertIsNone(error)
        finally:
            temp_file.unlink()
    
    def test_get_entry_id_when_null(self):
        """entry_id が null の場合"""
        markdown_content = """---
title: "テスト"
entry_id: null
---

記事本文
"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8', delete=False) as f:
            f.write(markdown_content)
            temp_file = Path(f.name)
        
        try:
            success, entry_id, error = get_entry_id(temp_file)
            
            self.assertTrue(success)
            self.assertIsNone(entry_id)  # null でも正常
            self.assertIsNone(error)
        finally:
            temp_file.unlink()


if __name__ == '__main__':
    import unittest
    unittest.main()
