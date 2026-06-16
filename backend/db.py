import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'trade.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # News table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS news (
            id TEXT PRIMARY KEY,
            title TEXT,
            content TEXT,
            summary TEXT,
            source TEXT,
            author TEXT,
            created_at TEXT,
            tickers TEXT,
            view_count INTEGER DEFAULT 0,
            url TEXT,
            raw_json TEXT
        )
    ''')
    
    # Stock tickers mapping to news (for query efficiency)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS news_tickers (
            news_id TEXT,
            ticker TEXT,
            PRIMARY KEY (news_id, ticker),
            FOREIGN KEY (news_id) REFERENCES news(id)
        )
    ''')
    
    # Portfolio holdings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS portfolio (
            ticker TEXT PRIMARY KEY,
            avg_price REAL,
            shares REAL
        )
    ''')
    
    conn.commit()
    conn.close()
    print(f"Database initialized at: {DB_PATH}")

if __name__ == '__main__':
    init_db()
