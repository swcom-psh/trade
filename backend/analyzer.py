import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime

def calculate_rsi(df, period=14):
    """Calculate Relative Strength Index (RSI)."""
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).copy()
    loss = (-delta.where(delta < 0, 0)).copy()

    # Calculate EMA
    avg_gain = gain.ewm(com=period - 1, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, adjust=False).mean()

    rs = avg_gain / (avg_loss + 1e-10) # avoid division by zero
    rsi = 100 - (100 / (1 + rs))
    return rsi

def calculate_macd(df, fast_period=12, slow_period=26, signal_period=9):
    """Calculate MACD, Signal Line, and Histogram."""
    ema_fast = df['Close'].ewm(span=fast_period, adjust=False).mean()
    ema_slow = df['Close'].ewm(span=slow_period, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
    macd_hist = macd_line - signal_line
    return macd_line, signal_line, macd_hist

def calculate_bollinger_bands(df, period=20, num_std=2):
    """Calculate Bollinger Bands (Upper, Middle, Lower)."""
    middle_band = df['Close'].rolling(window=period).mean()
    std_dev = df['Close'].rolling(window=period).std()
    upper_band = middle_band + (num_std * std_dev)
    lower_band = middle_band - (num_std * std_dev)
    return upper_band, middle_band, lower_band

def analyze_ticker(ticker_symbol, period="3mo", interval="1d"):
    """Fetches ticker history and calculates technical indicators and signals."""
    try:
        ticker = yf.Ticker(ticker_symbol)
        df = ticker.history(period=period, interval=interval)
        
        if df.empty or len(df) < 26:
            return {"error": f"Insufficient data for ticker {ticker_symbol}."}
            
        # Try to fetch real-time price from info to keep data up-to-date
        live_price = None
        try:
            # Try to get from fast_info first (extremely fast)
            if hasattr(ticker, 'fast_info') and 'last_price' in ticker.fast_info:
                live_price = ticker.fast_info['last_price']
            
            # Fallback to info
            if not live_price:
                info = ticker.info
                live_price = info.get('currentPrice') or info.get('regularMarketPrice')
        except Exception as e:
            print(f"Error fetching live price for {ticker_symbol}: {e}")

        # Inject/Merge live price into the historical DataFrame
        if live_price:
            today_str = datetime.now().strftime('%Y-%m-%d')
            last_date_str = df.index[-1].strftime('%Y-%m-%d')
            
            if last_date_str == today_str:
                df.iloc[-1, df.columns.get_loc('Close')] = live_price
                df.iloc[-1, df.columns.get_loc('High')] = max(df.iloc[-1]['High'], live_price)
                df.iloc[-1, df.columns.get_loc('Low')] = min(df.iloc[-1]['Low'], live_price)
            else:
                today_dt = pd.to_datetime(today_str).tz_localize(df.index.tz)
                new_row = pd.DataFrame({
                    'Open': [live_price],
                    'High': [live_price],
                    'Low': [live_price],
                    'Close': [live_price],
                    'Volume': [0],
                    'Dividends': [0.0],
                    'Stock Splits': [0.0]
                }, index=[today_dt])
                df = pd.concat([df, new_row])
            
        # Calculate indicators
        df['RSI'] = calculate_rsi(df)
        df['MACD'], df['MACD_Signal'], df['MACD_Hist'] = calculate_macd(df)
        df['BB_Upper'], df['BB_Middle'], df['BB_Lower'] = calculate_bollinger_bands(df)
        
        # Latest values
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        
        current_price = float(latest['Close'])
        rsi_val = float(latest['RSI'])
        macd_val = float(latest['MACD'])
        macd_sig = float(latest['MACD_Signal'])
        macd_hist = float(latest['MACD_Hist'])
        prev_macd_hist = float(prev['MACD_Hist'])
        bb_upper = float(latest['BB_Upper'])
        bb_middle = float(latest['BB_Middle'])
        bb_lower = float(latest['BB_Lower'])
        
        # Analyze signals
        signals = []
        score = 0 # range -3 to +3 (Negative: Sell, Positive: Buy)
        
        # RSI Signal
        if rsi_val < 30:
            signals.append("RSI 과매도 구간 (매수 신호)")
            score += 1
        elif rsi_val > 70:
            signals.append("RSI 과매수 구간 (매도 신호)")
            score -= 1
        else:
            signals.append("RSI 중립 구간")
            
        # MACD Signal
        if prev_macd_hist < 0 and macd_hist > 0:
            signals.append("MACD 골든크로스 발생 (매수 신호)")
            score += 1
        elif prev_macd_hist > 0 and macd_hist < 0:
            signals.append("MACD 데드크로스 발생 (매도 신호)")
            score -= 1
        else:
            signals.append("MACD 모멘텀 유지")
            
        # Bollinger Bands Signal
        if current_price <= bb_lower:
            signals.append("볼린저밴드 하단 이탈 (과매도 매수 신호)")
            score += 1
        elif current_price >= bb_upper:
            signals.append("볼린저밴드 상단 돌파 (과매수 매도 신호)")
            score -= 1
        else:
            signals.append("볼린저밴드 밴드 내부 횡보")
            
        # Final Decision
        if score >= 2:
            decision = "STRONG BUY"
        elif score == 1:
            decision = "BUY"
        elif score == -1:
            decision = "SELL"
        elif score <= -2:
            decision = "STRONG SELL"
        else:
            decision = "HOLD"
            
        # Calculate daily change
        change = float(df['Close'].pct_change().iloc[-1] * 100)
        
        # Convert index to string for JSON serialization
        history_data = []
        # Take last 30 days for charting
        chart_df = df.tail(30)
        for date, row in chart_df.iterrows():
            history_data.append({
                'date': date.strftime('%Y-%m-%d'),
                'open': float(row['Open']),
                'high': float(row['High']),
                'low': float(row['Low']),
                'close': float(row['Close']),
                'volume': int(row['Volume']),
                'rsi': float(row['RSI']) if not pd.isna(row['RSI']) else None,
                'macd': float(row['MACD']) if not pd.isna(row['MACD']) else None,
                'macd_sig': float(row['MACD_Signal']) if not pd.isna(row['MACD_Signal']) else None,
                'bb_upper': float(row['BB_Upper']) if not pd.isna(row['BB_Upper']) else None,
                'bb_middle': float(row['BB_Middle']) if not pd.isna(row['BB_Middle']) else None,
                'bb_lower': float(row['BB_Lower']) if not pd.isna(row['BB_Lower']) else None
            })
            
        company_name = ticker_symbol
        try:
            from korean_stocks import STOCKS
            for s in STOCKS:
                if s['symbol'].upper() == ticker_symbol.upper():
                    company_name = s['name']
                    break
        except Exception:
            pass
            
        if company_name == ticker_symbol:
            try:
                info = ticker.info
                company_name = info.get('longName', ticker_symbol)
            except Exception:
                pass
        
        return {
            "ticker": ticker_symbol,
            "company_name": company_name,
            "current_price": current_price,
            "change_pct": change,
            "rsi": rsi_val,
            "macd": macd_val,
            "macd_signal": macd_sig,
            "macd_hist": macd_hist,
            "bb_upper": bb_upper,
            "bb_middle": bb_middle,
            "bb_lower": bb_lower,
            "signals": signals,
            "decision": decision,
            "score": score,
            "history": history_data
        }
        
    except Exception as e:
        return {"error": f"Error analyzing ticker {ticker_symbol}: {str(e)}"}

if __name__ == '__main__':
    # Test analysis
    result = analyze_ticker("AAPL")
    if "error" not in result:
        print(f"Ticker: {result['ticker']} ({result['company_name']})")
        print(f"Price: {result['current_price']} ({result['change_pct']:.2f}%)")
        print(f"RSI: {result['rsi']:.2f}")
        print(f"Decision: {result['decision']}")
        print("Signals:")
        for sig in result['signals']:
            print(f"- {sig}")
    else:
        print(result["error"])
