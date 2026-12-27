#!/usr/bin/env python3
"""
移行済みブログ記事の自動検査スクリプト（メイン）

用途:
- Livedoor と はてなブログの対応記事を取得・比較
- 本文、画像、リンク、コード等の差異を検査
- JSON/CSV/Markdown レポートを生成

使用方法:
  python scripts/inspect_migrated_articles.py --mapping data/article-url-mapping.json --limit 10
  python scripts/inspect_migrated_articles.py --mapping data/article-url-mapping.json --all
"""

import json
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
import csv

from article_inspector import ArticleParser, ArticleInspector, Article

# ロギング設定
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ディレクトリ
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
REPORTS_DIR = PROJECT_DIR / "reports"

# 出力ファイル（試行/全件で分離）
def get_output_files(inspection_mode: str, timestamp: Optional[str] = None):
    """検査モードに応じた出力ファイルパスを取得"""
    if timestamp is None:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    if inspection_mode == 'trial':
        # 試行検査：タイムスタンプ付きで別ディレクトリに保存
        trial_dir = DATA_DIR / "trial"
        trial_dir.mkdir(parents=True, exist_ok=True)
        return {
            'json': trial_dir / f"article-inspection-trial-{timestamp}.json",
            'csv': trial_dir / f"article-inspection-trial-{timestamp}.csv",
            'issues_csv': trial_dir / f"article-inspection-issues-trial-{timestamp}.csv",
            'report': trial_dir / f"article-inspection-report-trial-{timestamp}.md",
        }
    else:
        # 全件検査：本体ディレクトリに保存（本来のファイル）
        return {
            'json': DATA_DIR / "article-inspection.json",
            'csv': DATA_DIR / "article-inspection.csv",
            'issues_csv': DATA_DIR / "article-inspection-issues.csv",
            'report': REPORTS_DIR / "article-inspection-report.md",
        }


def load_url_mapping(mapping_file: Path) -> Optional[Dict]:
    """URL 対応表を読み込む"""
    try:
        with open(mapping_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load mapping file: {e}")
        return None


def run_trial_inspection(mapping: Dict, limit: int = 10, include_needs_review: bool = False) -> Dict:
    """
    試行検査（少数記事）
    
    Args:
        mapping: article-url-mapping.json のデータ
        limit: 検査対象数
        include_needs_review: needs_review も検査対象に含めるか
    
    Returns:
        検査結果
    """
    logger.info(f"Starting trial inspection (limit={limit})")
    
    parser = ArticleParser()
    inspector = ArticleInspector(mapping)
    
    # 検査対象を選定
    target_articles = []
    for article in mapping.get('url_mappings', []):
        if article['migration_status'] == 'mapped':
            target_articles.append(article)
            if len(target_articles) >= limit:
                break
    
    if include_needs_review:
        for article in mapping.get('needs_review', []):
            if len(target_articles) >= limit:
                break
            target_articles.append(article)
    
    logger.info(f"Inspection target: {len(target_articles)} articles")
    
    inspection_results = {
        'metadata': {
            'generated_at': datetime.now().isoformat(),
            'inspection_mode': 'trial',
            'trial_limit': limit,
            'include_needs_review': include_needs_review,
            'inspection_target_count': len(target_articles),
            'inspection_success_count': 0,
            'fetch_error_count': 0,
            'parse_error_count': 0,
        },
        'articles': [],
        'issues': [],
        'statistics': {}
    }
    
    # 各記事を検査
    for idx, mapping_article in enumerate(target_articles, 1):
        livedoor_id = mapping_article['livedoor_id']
        livedoor_url = mapping_article['livedoor_url']
        hatena_url = mapping_article['hatena_url']
        
        logger.info(f"[{idx}/{len(target_articles)}] Inspecting {livedoor_id}...")
        
        # 旧記事を取得・解析
        old_success, old_article, old_error = parser.fetch_and_parse(livedoor_url, is_livedoor=True)
        if not old_success:
            logger.warning(f"  Failed to fetch old article: {old_error}")
        
        # 新記事を取得・解析
        new_success, new_article, new_error = parser.fetch_and_parse(hatena_url, is_livedoor=False)
        if not new_success:
            logger.warning(f"  Failed to fetch new article: {new_error}")
        
        # 検査実施
        overall_status, issues = inspector.inspect_pair(old_article, new_article, livedoor_url, hatena_url)
        
        # 結果記録
        result = {
            'livedoor_id': livedoor_id,
            'livedoor_url': livedoor_url,
            'hatena_url': hatena_url,
            'livedoor_title': mapping_article.get('livedoor_title', ''),
            'hatena_title': mapping_article.get('hatena_title', ''),
            'inspection_status': overall_status,
            'issues_count': len(issues),
            'issues': [
                {
                    'type': issue.issue_type,
                    'severity': issue.severity,
                    'detail': issue.detail,
                    'old_reference': issue.old_reference,
                    'suggested_reference': issue.suggested_reference,
                }
                for issue in issues
            ],
            'old_article': {
                'text_length': old_article.text_length,
                'image_count': len(old_article.images),
                'link_count': len(old_article.links),
                'code_block_count': len(old_article.code_blocks),
                'style_count': len(old_article.styles),
                'iframe_count': len(old_article.iframes),
                'fetch_error': old_error,
            },
            'new_article': {
                'text_length': new_article.text_length,
                'image_count': len(new_article.images),
                'link_count': len(new_article.links),
                'code_block_count': len(new_article.code_blocks),
                'style_count': len(new_article.styles),
                'iframe_count': len(new_article.iframes),
                'fetch_error': new_error,
                'legacy_image_count': len([img for img in new_article.images if 'livedoor.jp' in img.get('src', '')]),
                'legacy_link_count': len([link for link in new_article.links if link.get('is_internal_livedoor', False)]),
            },
        }
        
        inspection_results['articles'].append(result)
        
        # 統計更新
        if overall_status == 'no_issue_detected':
            inspection_results['metadata']['inspection_success_count'] += 1
        elif overall_status == 'fetch_error':
            inspection_results['metadata']['fetch_error_count'] += 1
        elif overall_status == 'parse_error':
            inspection_results['metadata']['parse_error_count'] += 1
        
        # 問題をグローバルリストに追加
        for issue in issues:
            inspection_results['issues'].append({
                'livedoor_id': livedoor_id,
                'livedoor_url': livedoor_url,
                'hatena_url': hatena_url,
                'issue_type': issue.issue_type,
                'severity': issue.severity,
                'detail': issue.detail,
                'old_reference': issue.old_reference,
                'suggested_reference': issue.suggested_reference,
            })
        
        # リクエスト頻度を制限（サーバー負荷軽減）
        if idx < len(target_articles):
            import time
            time.sleep(1)
    
    return inspection_results


def save_json_results(results: Dict, output_file: Path):
    """JSON 結果を保存"""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    logger.info(f"Saved JSON results: {output_file}")


def save_csv_results(results: Dict, output_file: Path):
    """CSV 結果を保存（記事ごと）"""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w', newline='', encoding='utf-8-sig') as f:
        fieldnames = [
            'livedoor_id', 'livedoor_url', 'hatena_url',
            'livedoor_title', 'hatena_title',
            'inspection_status',
            'livedoor_text_length', 'hatena_text_length', 'text_ratio',
            'livedoor_image_count', 'hatena_image_count', 'legacy_image_count',
            'livedoor_link_count', 'hatena_link_count', 'legacy_link_count',
            'livedoor_code_count', 'hatena_code_count',
            'issue_count', 'issue_types', 'notes'
        ]
        
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for article in results['articles']:
            old = article['old_article']
            new = article['new_article']
            text_ratio = new['text_length'] / old['text_length'] * 100 if old['text_length'] > 0 else 0
            
            writer.writerow({
                'livedoor_id': article['livedoor_id'],
                'livedoor_url': article['livedoor_url'],
                'hatena_url': article['hatena_url'],
                'livedoor_title': article['livedoor_title'],
                'hatena_title': article['hatena_title'],
                'inspection_status': article['inspection_status'],
                'livedoor_text_length': old['text_length'],
                'hatena_text_length': new['text_length'],
                'text_ratio': f"{text_ratio:.1f}%",
                'livedoor_image_count': old['image_count'],
                'hatena_image_count': new['image_count'],
                'legacy_image_count': new['legacy_image_count'],
                'livedoor_link_count': old['link_count'],
                'hatena_link_count': new['link_count'],
                'legacy_link_count': new['legacy_link_count'],
                'livedoor_code_count': old['code_block_count'],
                'hatena_code_count': new['code_block_count'],
                'issue_count': article['issues_count'],
                'issue_types': ','.join(set(issue['type'] for issue in article['issues'])),
                'notes': article['old_article'].get('fetch_error') or article['new_article'].get('fetch_error') or '',
            })
    
    logger.info(f"Saved CSV results: {output_file}")


def save_issues_csv(results: Dict, output_file: Path):
    """CSV 結果を保存（問題候補ごと）"""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w', newline='', encoding='utf-8-sig') as f:
        fieldnames = [
            'livedoor_id', 'livedoor_url', 'hatena_url',
            'issue_type', 'severity', 'detail',
            'old_reference', 'suggested_reference'
        ]
        
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for issue in results['issues']:
            writer.writerow({
                'livedoor_id': issue['livedoor_id'],
                'livedoor_url': issue['livedoor_url'],
                'hatena_url': issue['hatena_url'],
                'issue_type': issue['issue_type'],
                'severity': issue['severity'],
                'detail': issue['detail'],
                'old_reference': issue['old_reference'] or '',
                'suggested_reference': issue['suggested_reference'] or '',
            })
    
    logger.info(f"Saved issues CSV: {output_file}")


def generate_markdown_report(results: Dict, output_file: Path):
    """Markdown レポート生成"""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    metadata = results['metadata']
    
    report = f"""# 移行済みブログ記事検査レポート

## 概要

検査実施日: {metadata['generated_at']}  
検査モード: {metadata['inspection_mode']} (試行上限: {metadata.get('trial_limit', 'N/A')})

## 検査結果サマリー

| 項目 | 件数 |
|---|---:|
| 検査対象記事 | {metadata['inspection_target_count']} |
| 検査成功 | {metadata['inspection_success_count']} |
| 問題なし検出 | {len([a for a in results['articles'] if a['inspection_status'] == 'no_issue_detected'])} |
| 要確認 | {len([a for a in results['articles'] if a['inspection_status'] == 'needs_review'])} |
| 取得失敗 | {metadata['fetch_error_count']} |
| 解析失敗 | {metadata['parse_error_count']} |

## 問題候補の分布

"""
    
    # 問題タイプ別集計
    issue_counts = {}
    for issue in results['issues']:
        issue_type = issue['issue_type']
        issue_counts[issue_type] = issue_counts.get(issue_type, 0) + 1
    
    if issue_counts:
        report += "| 問題タイプ | 件数 | 重大度 |\n"
        report += "|---|---:|---|\n"
        for issue_type, count in sorted(issue_counts.items(), key=lambda x: -x[1]):
            # 重大度を推定
            severity_samples = [i['severity'] for i in results['issues'] if i['issue_type'] == issue_type]
            max_severity = max(severity_samples) if severity_samples else 'unknown'
            report += f"| {issue_type} | {count} | {max_severity} |\n"
        report += "\n"
    else:
        report += "(問題候補なし)\n\n"
    
    # 問題が検出された記事
    report += "## 問題が検出された記事\n\n"
    problem_articles = [a for a in results['articles'] if a['inspection_status'] == 'needs_review']
    
    if problem_articles:
        for article in problem_articles[:10]:  # 最初の10件を表示
            report += f"### {article['livedoor_id']}: {article['hatena_title']}\n\n"
            report += f"- 旧URL: {article['livedoor_url']}\n"
            report += f"- 新URL: {article['hatena_url']}\n"
            report += f"- 問題件数: {article['issues_count']}\n"
            report += "\n**検出された問題:**\n\n"
            
            for issue in article['issues']:
                report += f"- **{issue['type']}** ({issue['severity']}): {issue['detail']}\n"
            
            # 本文比較
            old = article['old_article']
            new = article['new_article']
            text_ratio = new['text_length'] / old['text_length'] * 100 if old['text_length'] > 0 else 0
            report += f"\n**本文:** {old['text_length']} → {new['text_length']} 文字 ({text_ratio:.1f}%)\n"
            report += f"**画像:** {old['image_count']} → {new['image_count']} 枚 (旧ホスト: {new['legacy_image_count']})\n"
            report += f"**リンク:** {old['link_count']} → {new['link_count']} 個 (旧内部: {new['legacy_link_count']})\n"
            report += f"**コード:** {old['code_block_count']} → {new['code_block_count']} ブロック\n\n"
        
        if len(problem_articles) > 10:
            report += f"\n... 他 {len(problem_articles) - 10} 記事\n\n"
    else:
        report += "(問題が検出されていません)\n\n"
    
    # 検査対象外の理由
    report += "## 注釈\n\n"
    report += "- **問題なし検出**: 実施した検査で問題を検出しなかった記事（移行の完全性を保証しません）\n"
    report += "- **要確認**: 1件以上の問題候補を検出した記事\n"
    report += "- **取得失敗**: 記事HTMLの取得に失敗\n"
    report += "- **解析失敗**: 本文領域の解析に失敗\n"
    report += "- **試行モード**: 少数記事での検証用結果です\n\n"
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(report)
    
    logger.info(f"Saved markdown report: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description='移行済みブログ記事の自動検査'
    )
    parser.add_argument(
        '--mapping',
        type=Path,
        required=True,
        help='article-url-mapping.json のパス'
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        '--limit',
        type=int,
        default=10,
        help='試行検査の対象記事数（デフォルト: 10）'
    )
    group.add_argument(
        '--all',
        action='store_true',
        help='全記事を検査'
    )
    parser.add_argument(
        '--include-review',
        action='store_true',
        help='needs_review も検査対象に含める'
    )
    
    args = parser.parse_args()
    
    # 対応表を読み込む
    mapping = load_url_mapping(args.mapping)
    if not mapping:
        logger.error("Failed to load mapping file")
        return 1
    
    # 検査実施
    if args.all:
        logger.info("全記事検査モード")
        inspection_mode = 'full'
        limit = len(mapping.get('url_mappings', []))
    else:
        inspection_mode = 'trial'
        limit = args.limit
    
    results = run_trial_inspection(mapping, limit=limit, include_needs_review=args.include_review)
    # inspection_mode を metadata に設定
    results['metadata']['inspection_mode'] = inspection_mode
    
    # 出力ファイルパスを取得
    output_files = get_output_files(inspection_mode)
    
    # 結果保存
    save_json_results(results, output_files['json'])
    save_csv_results(results, output_files['csv'])
    save_issues_csv(results, output_files['issues_csv'])
    generate_markdown_report(results, output_files['report'])
    
    logger.info("Inspection completed successfully")
    
    # サマリー表示
    meta = results['metadata']
    print("\n" + "=" * 80)
    print("検査完了")
    print("=" * 80)
    print(f"検査モード: {inspection_mode}")
    print(f"検査対象: {meta['inspection_target_count']} 記事")
    print(f"成功: {meta['inspection_success_count']} 記事")
    print(f"要確認: {len([a for a in results['articles'] if a['inspection_status'] == 'needs_review'])} 記事")
    print(f"取得失敗: {meta['fetch_error_count']} 記事")
    print(f"検出された問題: {len(results['issues'])} 件")
    print()
    print(f"出力ファイル:")
    print(f"  - {output_files['json']}")
    print(f"  - {output_files['csv']}")
    print(f"  - {output_files['issues_csv']}")
    print(f"  - {output_files['report']}")
    
    return 0


if __name__ == '__main__':
    exit(main())
