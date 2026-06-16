import requests
import json
import sqlite3
import time
import os
import sys
from datetime import datetime

# Adjust path to import db.py
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from db import get_db_connection, init_db

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json',
    'Referer': 'https://www.saveticker.com/news'
}

def fetch_latest_news_list(page=1, page_size=20):
    """Fetches list of news from saveticker API."""
    url = f"https://www.saveticker.com/api/news/list?page={page}&page_size={page_size}&sort=created_at_desc"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            data = response.json()
            return data.get('news_list', [])
        else:
            print(f"Error fetching news list: HTTP {response.status_code}")
            return []
    except Exception as e:
        print(f"Connection error fetching news list: {e}")
        return []

def fetch_news_detail(news_id):
    """Fetches detail of a single news item."""
    url = f"https://www.saveticker.com/api/news/detail?id={news_id}"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            print(f"Error fetching news detail for {news_id}: HTTP {response.status_code}")
            return None
    except Exception as e:
        print(f"Connection error fetching news detail for {news_id}: {e}")
        return None

def parse_news_item(detail):
    """Parses a news detail JSON and extracts fields, preferring Korean translations."""
    if not detail:
        return None
        
    news_id = detail.get('id')
    source = detail.get('source', '')
    author = detail.get('author_name', '')
    created_at = detail.get('created_at', '')
    view_count = detail.get('view_count', 0)
    
    # Extract Title (prefer ko_KR translation, fallback to English or base title)
    title = detail.get('title', '')
    translations = detail.get('translations', {})
    translated_data = translations.get('translated', {})
    
    # Check Korean translation
    ko_trans = translated_data.get('ko_KR', {})
    en_trans = translated_data.get('en_US', {})
    
    if ko_trans and ko_trans.get('title'):
        title = ko_trans.get('title')
    elif en_trans and en_trans.get('title'):
        title = en_trans.get('title')
        
    # Extract Content
    content = ""
    # Try Korean content first
    ko_content_blocks = ko_trans.get('content') if isinstance(ko_trans, dict) else None
    en_content_blocks = en_trans.get('content') if isinstance(en_trans, dict) else None
    base_content_blocks = detail.get('content')
    
    blocks_to_use = None
    if ko_content_blocks and len(ko_content_blocks) > 0:
        blocks_to_use = ko_content_blocks
    elif en_content_blocks and len(en_content_blocks) > 0:
        blocks_to_use = en_content_blocks
    elif base_content_blocks and isinstance(base_content_blocks, list):
        blocks_to_use = base_content_blocks
        
    if blocks_to_use:
        # Join text content blocks
        content_parts = []
        for block in blocks_to_use:
            if isinstance(block, dict) and block.get('type') == 'text':
                content_parts.append(block.get('content', ''))
        content = "".join(content_parts)
    elif isinstance(base_content_blocks, str):
        content = base_content_blocks
        
    # Extract Summary
    summary = ""
    ko_summary_blocks = ko_trans.get('summary') if isinstance(ko_trans, dict) else None
    if ko_summary_blocks and isinstance(ko_summary_blocks, list):
        summary_parts = []
        for block in ko_summary_blocks:
            if isinstance(block, dict) and block.get('type') == 'text':
                summary_parts.append(block.get('content', '').strip())
        summary = "\n".join([f"- {p}" for p in summary_parts if p])
        
    # Extract Tickers (related stock symbols)
    tickers_list = []
    tickers_data = detail.get('tickers', [])
    if tickers_data:
        for t in tickers_data:
            if isinstance(t, dict) and t.get('name'):
                tickers_list.append(t.get('name'))
            elif isinstance(t, str):
                tickers_list.append(t)
    tickers_str = ",".join(tickers_list)
    
    # Construct original URL
    url = f"https://www.saveticker.com/news/{news_id}"
    
    return {
        'id': news_id,
        'title': title.strip(),
        'content': content.strip(),
        'summary': summary.strip(),
        'source': source,
        'author': author,
        'created_at': created_at,
        'tickers': tickers_str,
        'view_count': view_count,
        'url': url,
        'raw_json': json.dumps(detail, ensure_ascii=False)
    }

def save_news_to_db(parsed_news):
    """Saves a parsed news dict to the SQLite database."""
    if not parsed_news:
        return False
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Insert news
        cursor.execute('''
            INSERT OR REPLACE INTO news 
            (id, title, content, summary, source, author, created_at, tickers, view_count, url, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            parsed_news['id'],
            parsed_news['title'],
            parsed_news['content'],
            parsed_news['summary'],
            parsed_news['source'],
            parsed_news['author'],
            parsed_news['created_at'],
            parsed_news['tickers'],
            parsed_news['view_count'],
            parsed_news['url'],
            parsed_news['raw_json']
        ))
        
        # Insert ticker mappings
        if parsed_news['tickers']:
            tickers = parsed_news['tickers'].split(',')
            for ticker in tickers:
                cursor.execute('''
                    INSERT OR REPLACE INTO news_tickers (news_id, ticker)
                    VALUES (?, ?)
                ''', (parsed_news['id'], ticker.strip()))
                
        conn.commit()
        return True
    except Exception as e:
        print(f"DB Error saving news {parsed_news['id']}: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

def collect_news(pages=1, page_size=20, delay_seconds=1):
    """Main function to collect news and save them to the database."""
    print("Initializing Database...")
    init_db()
    
    total_saved = 0
    print(f"Collecting latest news from Saveticker (Pages: {pages}, Page Size: {page_size})...")
    
    for page in range(1, pages + 1):
        print(f"Fetching page {page}...")
        news_list = fetch_latest_news_list(page=page, page_size=page_size)
        if not news_list:
            print(f"No news found on page {page}.")
            break
            
        print(f"Found {len(news_list)} news items on page {page}. Fetching details...")
        for i, item in enumerate(news_list):
            news_id = item.get('id')
            if not news_id:
                continue
                
            # Check if news already exists to avoid redundant fetch
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM news WHERE id = ?", (news_id,))
            exists = cursor.fetchone()
            conn.close()
            
            if exists:
                print(f"[{i+1}/{len(news_list)}] News {news_id} already exists in DB. Skipping detail fetch.")
                continue
                
            print(f"[{i+1}/{len(news_list)}] Fetching detail for news {news_id}...")
            detail = fetch_news_detail(news_id)
            if detail:
                parsed = parse_news_item(detail)
                if parsed:
                    saved = save_news_to_db(parsed)
                    if saved:
                        total_saved += 1
            
            # Anti-throttling delay
            time.sleep(delay_seconds)
            
    print(f"\nCollection finished! Total new articles added to DB: {total_saved}")
    return total_saved

if __name__ == '__main__':
    # Default to fetching 1 page (20 articles)
    collect_news(pages=1, page_size=10, delay_seconds=1)
