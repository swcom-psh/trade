from flask import Flask, request, jsonify
from flask_cors import CORS
import sqlite3
import yfinance as yf
import pandas as pd
import requests
import threading
import sys
import os
import re
import json

# Manual env loader to load GEMINI_API_KEY from .env
def load_env():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
    if os.path.exists(env_path):
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip() and not line.startswith('#'):
                    parts = line.strip().split('=', 1)
                    if len(parts) == 2:
                        os.environ[parts[0].strip()] = parts[1].strip()

load_env()

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from db import get_db_connection
from analyzer import analyze_ticker
from news_collector import collect_news
from korean_stocks import STOCKS

app = Flask(__name__)
CORS(app) # Enable CORS for frontend integration

# Global variable to check if collector is running
collector_running = False

@app.route('/api/news', methods=['GET'])
def get_news():
    """Retrieve news articles, optionally filtered by ticker."""
    ticker = request.args.get('ticker', '').strip().upper()
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        if ticker:
            # Query news associated with the ticker, or containing the ticker in title/content
            cursor.execute('''
                SELECT n.* FROM news n
                LEFT JOIN news_tickers nt ON n.id = nt.news_id
                WHERE nt.ticker = ? OR n.title LIKE ? OR n.content LIKE ?
                ORDER BY n.created_at DESC LIMIT 20
            ''', (ticker, f'%{ticker}%', f'%{ticker}%'))
        else:
            # General latest news
            cursor.execute('SELECT * FROM news ORDER BY created_at DESC LIMIT 30')
            
        rows = cursor.fetchall()
        news_list = []
        for r in rows:
            news_list.append({
                'id': r['id'],
                'title': r['title'],
                'content': r['content'],
                'summary': r['summary'],
                'source': r['source'],
                'author': r['author'],
                'created_at': r['created_at'],
                'tickers': r['tickers'],
                'view_count': r['view_count'],
                'url': r['url']
            })
        return jsonify(news_list)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/news/collect', methods=['POST'])
def trigger_news_collection():
    """Triggers background news collection."""
    global collector_running
    if collector_running:
        return jsonify({"status": "error", "message": "News collection is already running."}), 400
        
    def run_collector():
        global collector_running
        collector_running = True
        try:
            collect_news(pages=1, page_size=15, delay_seconds=1.5)
        except Exception as e:
            print("Background news collection error:", e)
        finally:
            collector_running = False
            
    thread = threading.Thread(target=run_collector)
    thread.start()
    return jsonify({"status": "success", "message": "News collection started in background."})

@app.route('/api/analyze', methods=['GET'])
def get_analysis():
    """Analyze a single stock symbol using technical indicators."""
    ticker = request.args.get('ticker', '').strip().upper()
    if not ticker:
        return jsonify({"error": "Ticker symbol is required."}), 400
        
    analysis = analyze_ticker(ticker)
    if "error" in analysis:
        return jsonify(analysis), 400
        
    return jsonify(analysis)

def get_current_exchange_rate():
    """Helper to get current USD/KRW exchange rate from cache or yfinance."""
    if market_overview_cache["data"]:
        return market_overview_cache["data"]["usdkrw"]["price"]
    try:
        ticker = yf.Ticker('USDKRW=X')
        today_data = ticker.history(period="1d")
        if not today_data.empty:
            return float(today_data['Close'].iloc[-1])
    except Exception as e:
        print("Error fetching exchange rate:", e)
    return 1380.0 # standard fallback

@app.route('/api/portfolio', methods=['GET'])
def get_portfolio():
    """Retrieve holdings and calculate real-time profits/losses in USD and KRW."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM portfolio')
    rows = cursor.fetchall()
    conn.close()
    
    exchange_rate = get_current_exchange_rate()
    
    holdings = []
    total_cost_usd = 0.0
    total_value_usd = 0.0
    
    for r in rows:
        ticker = r['ticker']
        avg_price = r['avg_price']
        shares = r['shares']
        
        # Determine currency: .KS / .KQ are KRW, others are USD
        currency = 'KRW' if (ticker.endswith('.KS') or ticker.endswith('.KQ')) else 'USD'
        
        # Fetch current price via yfinance (cache-friendly daily close fallback)
        current_price = avg_price # fallback
        change_pct = 0.0
        company_name = ticker
        
        try:
            yf_ticker = yf.Ticker(ticker)
            # Fetch 2d to get current and yesterday's price for change_pct calculation
            today_data = yf_ticker.history(period="2d")
            if not today_data.empty:
                current_price = float(today_data['Close'].iloc[-1])
                
                # Check local dictionary for company name first
                company_name = ticker
                for s in STOCKS:
                    if s['symbol'].upper() == ticker.upper():
                        company_name = s['name']
                        break
                
                # Fallback to info for unknown tickers
                if company_name == ticker:
                    try:
                        info = yf_ticker.info
                        company_name = info.get('longName', ticker)
                    except Exception:
                        pass
                
                # Calculate daily change percent
                if len(today_data) > 1:
                    prev_close = float(today_data['Close'].iloc[-2])
                    change_pct = ((current_price - prev_close) / prev_close) * 100
                else:
                    open_price = float(today_data['Open'].iloc[-1])
                    change_pct = ((current_price - open_price) / open_price) * 100
        except Exception as e:
            print(f"Error fetching real-time price for {ticker}: {e}")
            
        cost_basis = avg_price * shares
        current_val = current_price * shares
        profit_loss = current_val - cost_basis
        profit_loss_pct = (profit_loss / cost_basis * 100) if cost_basis > 0 else 0.0
        
        # Convert to USD and KRW for totals
        if currency == 'KRW':
            usd_cost = cost_basis / exchange_rate
            usd_value = current_val / exchange_rate
            krw_cost = cost_basis
            krw_value = current_val
        else:
            usd_cost = cost_basis
            usd_value = current_val
            krw_cost = cost_basis * exchange_rate
            krw_value = current_val * exchange_rate
            
        total_cost_usd += usd_cost
        total_value_usd += usd_value
        
        holdings.append({
            'ticker': ticker,
            'company_name': company_name,
            'currency': currency,
            'avg_price': avg_price,
            'shares': shares,
            'current_price': current_price,
            'change_pct': change_pct,
            'cost_basis': cost_basis,
            'current_value': current_val,
            'profit_loss': profit_loss,
            'profit_loss_pct': profit_loss_pct,
            'usd_cost': usd_cost,
            'usd_value': usd_value,
            'krw_cost': krw_cost,
            'krw_value': krw_value
        })
        
    total_profit_loss_usd = total_value_usd - total_cost_usd
    total_profit_loss_pct = (total_profit_loss_usd / total_cost_usd * 100) if total_cost_usd > 0 else 0.0
    
    total_cost_krw = total_cost_usd * exchange_rate
    total_value_krw = total_value_usd * exchange_rate
    total_profit_loss_krw = total_value_krw - total_cost_krw
    
    return jsonify({
        'holdings': holdings,
        'summary': {
            'total_cost_usd': total_cost_usd,
            'total_value_usd': total_value_usd,
            'total_profit_loss_usd': total_profit_loss_usd,
            'total_profit_loss_pct': total_profit_loss_pct,
            'total_cost_krw': total_cost_krw,
            'total_value_krw': total_value_krw,
            'total_profit_loss_krw': total_profit_loss_krw,
            'exchange_rate': exchange_rate
        }
    })

@app.route('/api/portfolio', methods=['POST'])
def add_portfolio_item():
    """Add or update a holding in the portfolio."""
    data = request.get_json()
    if not data or 'ticker' not in data or 'avg_price' not in data or 'shares' not in data:
        return jsonify({"error": "Missing ticker, avg_price, or shares in request."}), 400
        
    ticker = data['ticker'].strip().upper()
    try:
        avg_price = float(data['avg_price'])
        shares = float(data['shares'])
    except ValueError:
        return jsonify({"error": "avg_price and shares must be numeric values."}), 400
        
    if avg_price <= 0 or shares <= 0:
        return jsonify({"error": "Price and shares must be greater than zero."}), 400
        
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Upsert: if exists, calculate weighted average price or just replace
        cursor.execute('SELECT avg_price, shares FROM portfolio WHERE ticker = ?', (ticker,))
        existing = cursor.fetchone()
        
        if existing:
            # Weighted average price calculation
            old_price = existing['avg_price']
            old_shares = existing['shares']
            new_shares = old_shares + shares
            new_avg_price = ((old_price * old_shares) + (avg_price * shares)) / new_shares
            
            cursor.execute('''
                UPDATE portfolio 
                SET avg_price = ?, shares = ?
                WHERE ticker = ?
            ''', (new_avg_price, new_shares, ticker))
        else:
            cursor.execute('''
                INSERT INTO portfolio (ticker, avg_price, shares)
                VALUES (?, ?, ?)
            ''', (ticker, avg_price, shares))
            
        conn.commit()
        return jsonify({"status": "success", "message": f"Added/Updated {ticker} in portfolio."})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/portfolio', methods=['DELETE'])
def delete_portfolio_item():
    """Remove a stock from the portfolio."""
    ticker = request.args.get('ticker', '').strip().upper()
    if not ticker:
        return jsonify({"error": "Ticker symbol is required."}), 400
        
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM portfolio WHERE ticker = ?', (ticker,))
        conn.commit()
        return jsonify({"status": "success", "message": f"Removed {ticker} from portfolio."})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/report', methods=['GET'])
def generate_report():
    """Generates a detailed investment report for a ticker."""
    ticker = request.args.get('ticker', '').strip().upper()
    if not ticker:
        return jsonify({"error": "Ticker symbol is required."}), 400
        
    analysis = analyze_ticker(ticker)
    if "error" in analysis:
        return jsonify(analysis), 400
        
    # Get latest news related to the ticker
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT title, source, created_at, summary FROM news
        WHERE title LIKE ? OR content LIKE ?
        ORDER BY created_at DESC LIMIT 3
    ''', (f'%{ticker}%', f'%{ticker}%'))
    news_rows = cursor.fetchall()
    conn.close()
    
    related_news = []
    for r in news_rows:
        related_news.append({
            'title': r['title'],
            'source': r['source'],
            'date': r['created_at'][:10],
            'summary': r['summary']
        })
        
    # Standard recommendations calculations
    curr_price = analysis['current_price']
    decision = analysis['decision']
    
    # Calculate targets & stop losses
    if decision in ["STRONG BUY", "BUY"]:
        target_price = analysis['bb_upper'] if analysis['bb_upper'] > curr_price else curr_price * 1.15
        stop_loss = analysis['bb_lower'] if analysis['bb_lower'] < curr_price else curr_price * 0.93
        rationale = "기술적 지표가 하락 에너지를 모두 소진했거나 골든크로스를 기록하여 반등 가능성이 높습니다. 적극적인 매수를 고려할 만한 자리입니다."
    elif decision in ["STRONG SELL", "SELL"]:
        target_price = analysis['bb_lower'] if analysis['bb_lower'] < curr_price else curr_price * 0.85
        stop_loss = analysis['bb_upper'] if analysis['bb_upper'] > curr_price else curr_price * 1.07
        rationale = "가격이 볼린저밴드 상단을 돌파했거나 RSI 과매수 신호, 혹은 MACD 데드크로스가 포착되어 단기 조정 가능성이 큽니다. 비중 조절 및 매도를 추천합니다."
    else:
        target_price = analysis['bb_middle'] or curr_price * 1.05
        stop_loss = curr_price * 0.95
        rationale = "주요 모멘텀 지표가 중립 영역에 머물러 있어 뚜렷한 추세가 보이지 않습니다. 기존 포지션을 유지하며 추가 방향성을 관망하는 것을 권장합니다."
        
    # Attempt to use Gemini API to generate a high-quality report
    api_key = os.environ.get('GEMINI_API_KEY')
    gemini_model = os.environ.get('GEMINI_MODEL', 'gemini-2.0-flash')
    
    gemini_used = False
    gemini_error = None
    
    if api_key:
        news_text = "\n".join([f"- [{n['source']}] {n['title']}: {n['summary'] or '요약 없음'}" for n in related_news])
        prompt = f"""
당신은 최고의 금융 투자 분석가 AI입니다. 다음 주식 정보와 최신 뉴스 데이터를 바탕으로 한글로 작성된 전문적이고 객관적인 투자 보고서를 생성해 주세요.

[주식 기본 정보]
- 종목명: {analysis['company_name']} ({ticker})
- 현재가: ${curr_price:.2f}
- 당일 등락률: {analysis['change_pct']:.2f}%

[기술적 분석 지표]
- RSI (14): {analysis['rsi']:.2f}
- MACD: {analysis['macd']:.4f} (Signal: {analysis['macd_signal']:.4f}, Hist: {analysis['macd_hist']:.4f})
- 볼린저 밴드: 상단 ${analysis['bb_upper']:.2f}, 중단 ${analysis['bb_middle']:.2f}, 하단 ${analysis['bb_lower']:.2f}
- 로컬 알고리즘 매매 의견: {decision}

[최근 관련 뉴스]
{news_text if news_text else "최근 관련 뉴스가 없습니다."}

아래 JSON 형식으로만 응답해 주세요. 추가적인 설명이나 백틱(```json) 없이 순수 JSON만 반환해야 합니다:
{{
  "rationale": "최근 뉴스 이슈와 기술적 보조지표(RSI, MACD, 볼린저 밴드 등)의 상태를 유기적으로 결합하여 분석한 구체적이고 전문적인 투자 판단 근거 (3-4문장 내외의 정제된 한국어로 작성)",
  "target_price": {target_price:.2f} 또는 기술적 분석 및 최근 모멘텀을 고려해 타당하게 산출한 새로운 목표가 숫자,
  "stop_loss": {stop_loss:.2f} 또는 기술적 분석 및 최근 모멘텀을 고려해 타당하게 산출한 새로운 손절가 숫자,
  "summary_advice": "한 줄로 정리된 최종 권고 의견 및 요약"
}}
"""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        payload = {
            "contents": [
                {"parts": [{"text": prompt}]}
            ],
            "generationConfig": {
                "responseMimeType": "application/json"
            }
        }
        
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=8)
            if r.status_code == 200:
                res_data = r.json()
                content_text = res_data['candidates'][0]['content']['parts'][0]['text'].strip()
                if content_text.startswith("```"):
                    lines = content_text.split("\n")
                    if lines[0].startswith("```"):
                        lines = lines[1:]
                    if lines[-1].startswith("```"):
                        lines = lines[:-1]
                    content_text = "\n".join(lines).strip()
                
                gemini_report = json.loads(content_text)
                rationale = gemini_report.get('rationale', rationale)
                target_price = float(gemini_report.get('target_price', target_price))
                stop_loss = float(gemini_report.get('stop_loss', stop_loss))
                analysis['summary_advice'] = gemini_report.get('summary_advice')
                gemini_used = True
            else:
                gemini_error = f"HTTP {r.status_code}"
                print(f"Gemini API returned status {r.status_code}: {r.text[:200]}")
        except Exception as e:
            gemini_error = str(e)
            print("Failed to run Gemini analysis:", e)
            
    # Generate full report text
    report = {
        'ticker': ticker,
        'company_name': analysis['company_name'],
        'current_price': curr_price,
        'change_pct': analysis['change_pct'],
        'decision': decision,
        'target_price': target_price,
        'stop_loss': stop_loss,
        'rationale': rationale,
        'indicators': {
            'rsi': analysis['rsi'],
            'macd': analysis['macd'],
            'macd_signal': analysis['macd_signal'],
            'bb_upper': analysis['bb_upper'],
            'bb_middle': analysis['bb_middle'],
            'bb_lower': analysis['bb_lower']
        },
        'related_news': related_news,
        'gemini_used': gemini_used
    }
    if gemini_error:
        report['gemini_error'] = gemini_error
    if 'summary_advice' in analysis:
        report['summary_advice'] = analysis['summary_advice']
    
    return jsonify(report)

@app.route('/api/search', methods=['GET'])
def search_tickers():
    """Search for matching stock tickers using local DB and Yahoo Finance search API."""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify([])
        
    # 1. Local Search (handles Korean stock name search)
    local_results = []
    query_lower = query.lower()
    
    for item in STOCKS:
        # Match name or symbol
        if query_lower in item['name'].lower() or query_lower in item['symbol'].lower():
            local_results.append({
                'symbol': item['symbol'],
                'name': item['name'],
                'exchange': item['exchange']
            })
            
    # 2. Yahoo Finance Search (if query is not purely Korean)
    has_korean = bool(re.search('[가-힣]', query))
    yahoo_results = []
    
    if not has_korean:
        url = f"https://query2.finance.yahoo.com/v1/finance/search?q={query}"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        try:
            r = requests.get(url, headers=headers, timeout=5)
            if r.status_code == 200:
                data = r.json()
                quotes = data.get('quotes', [])
                for q in quotes:
                    quote_type = q.get('quoteType', '')
                    if quote_type in ['EQUITY', 'ETF', 'INDEX']:
                        name = q.get('shortname') or q.get('longname') or q.get('symbol')
                        yahoo_results.append({
                            'symbol': q.get('symbol'),
                            'name': name,
                            'exchange': q.get('exchange', '')
                        })
        except Exception as e:
            print("Yahoo Search API error:", e)
            
    # 3. Merge and deduplicate (Local results first, then Yahoo results)
    merged = []
    seen_symbols = set()
    
    for item in local_results:
        if item['symbol'] not in seen_symbols:
            seen_symbols.add(item['symbol'])
            merged.append(item)
            
    for item in yahoo_results:
        if item['symbol'] not in seen_symbols:
            seen_symbols.add(item['symbol'])
            merged.append(item)
            
    return jsonify(merged[:8])

market_overview_cache = {
    "data": None,
    "last_updated": 0
}

@app.route('/api/market-overview', methods=['GET'])
def get_market_overview():
    """Fetches real-time indexes (Nasdaq, S&P 500, KOSPI, KOSDAQ) and USD/KRW exchange rate."""
    import time
    now = time.time()
    # Cache for 45 seconds to keep it fresh but avoid rate limit
    if market_overview_cache["data"] and (now - market_overview_cache["last_updated"] < 45):
        return jsonify(market_overview_cache["data"])
        
    tickers = {
        'nasdaq': '^IXIC',  # Nasdaq Composite
        'sp500': '^GSPC',   # S&P 500
        'kospi': '^KS11',   # KOSPI
        'kosdaq': '^KQ11',  # KOSDAQ
        'usdkrw': 'USDKRW=X' # USD/KRW Exchange Rate
    }
    
    results = {}
    for name, ticker in tickers.items():
        try:
            yf_ticker = yf.Ticker(ticker)
            today_data = yf_ticker.history(period="2d") # Get 2 days to calculate change percent
            if not today_data.empty:
                current_price = float(today_data['Close'].iloc[-1])
                prev_price = float(today_data['Close'].iloc[-2]) if len(today_data) > 1 else current_price
                change = current_price - prev_price
                change_pct = (change / prev_price * 100) if prev_price > 0 else 0.0
                results[name] = {
                    'price': current_price,
                    'change': change,
                    'change_pct': change_pct
                }
            else:
                # Try info fallback
                info = yf_ticker.info
                price = info.get('regularMarketPrice') or info.get('previousClose') or 0.0
                prev = info.get('previousClose') or price
                change = price - prev
                change_pct = (change / prev * 100) if prev > 0 else 0.0
                results[name] = {
                    'price': price,
                    'change': change,
                    'change_pct': change_pct
                }
        except Exception as e:
            print(f"Error fetching index {name}: {e}")
            results[name] = {'price': 0.0, 'change': 0.0, 'change_pct': 0.0}
            
    # Set fallback if exchange rate failed or is invalid
    if results['usdkrw']['price'] <= 0.0:
        results['usdkrw']['price'] = 1380.0
        
    market_overview_cache["data"] = results
    market_overview_cache["last_updated"] = now
    
    return jsonify(results)

if __name__ == '__main__':
    # Run server on port 5000
    app.run(debug=True, host='0.0.0.0', port=5000)
