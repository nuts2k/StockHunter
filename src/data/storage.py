import sqlite3
import pandas as pd
from typing import Dict, Any, Optional
from datetime import datetime

class Storage:
    def __init__(self, db_path: str = "stocker_hunter.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize the SQLite database schema."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create table for crossover state
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS crossover_state (
                symbol TEXT,
                ma_period INTEGER,
                state TEXT,
                since_date TEXT,
                alerted INTEGER DEFAULT 0,
                PRIMARY KEY (symbol, ma_period)
            )
        ''')
        
        # Check if 'alerted' column exists (migration for existing users)
        cursor.execute("PRAGMA table_info(crossover_state)")
        columns = [info[1] for info in cursor.fetchall()]
        if 'alerted' not in columns:
            cursor.execute("ALTER TABLE crossover_state ADD COLUMN alerted INTEGER DEFAULT 0")

        # Create table for stock prices
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS stock_prices (
                symbol TEXT,
                date TEXT,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume REAL,
                updated_at TIMESTAMP,
                PRIMARY KEY (symbol, date)
            )
        ''')
        
        # Check if updated_at column exists (for migration)
        cursor.execute("PRAGMA table_info(stock_prices)")
        columns = [info[1] for info in cursor.fetchall()]
        if 'updated_at' not in columns:
            print("Migrating database: Adding updated_at column to stock_prices...")
            cursor.execute("ALTER TABLE stock_prices ADD COLUMN updated_at TIMESTAMP")
        
        conn.commit()
        conn.close()

    def get_state(self, symbol: str, ma_period: int) -> Optional[Dict]:
        """Retrieve the last known state for a symbol and MA period."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT state, since_date, alerted FROM crossover_state WHERE symbol = ? AND ma_period = ?', (symbol, ma_period))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'state': row[0],
                'since_date': row[1],
                'alerted': bool(row[2])
            }
        return None

    def save_state(self, symbol: str, ma_period: int, state: str, since_date: str, alerted: bool):
        """Save the current state."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR REPLACE INTO crossover_state (symbol, ma_period, state, since_date, alerted)
            VALUES (?, ?, ?, ?, ?)
        ''', (symbol, ma_period, state, since_date, int(alerted)))
        conn.commit()
        conn.close()

    def get_latest_date(self, symbol: str) -> Optional[str]:
        """Get the latest date available in storage for a symbol."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT MAX(date) FROM stock_prices WHERE symbol = ?', (symbol,))
        row = cursor.fetchone()
        conn.close()
        return row[0] if row else None

    def get_latest_record(self, symbol: str) -> Optional[Dict]:
        """Get the latest record (date, close, and updated_at) for a symbol."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT date, close, updated_at FROM stock_prices WHERE symbol = ? ORDER BY date DESC LIMIT 1', (symbol,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'date': row[0],
                'close': row[1],
                'updated_at': row[2]
            }
        return None

    def save_prices(self, symbol: str, df: pd.DataFrame):
        """Save historical prices to storage."""
        if df.empty:
            return
            
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        data_to_insert = []
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        for date, row in df.iterrows():
            date_str = date.strftime("%Y-%m-%d")
            data_to_insert.append((
                symbol, 
                date_str, 
                row['Open'], 
                row['High'], 
                row['Low'], 
                row['Close'], 
                row['Volume'],
                now
            ))
            
        cursor.executemany('''
            INSERT OR REPLACE INTO stock_prices (symbol, date, open, high, low, close, volume, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', data_to_insert)
        
        conn.commit()
        conn.close()

    def get_prices(self, symbol: str, days: int = 365) -> Any:
        """Retrieve recent price history for a symbol."""
        import pandas as pd
        
        conn = sqlite3.connect(self.db_path)
        # Get data from the last N days roughly (limit by count)
        # We want enough data to calculate MAs. 
        # If we need 30-day MA, we need at least 30 rows + buffer.
        # Let's just fetch by limit for simplicity or date range if needed.
        # Fetching by date range is safer.
        
        query = '''
            SELECT date, open, high, low, close, volume 
            FROM stock_prices 
            WHERE symbol = ? 
            ORDER BY date ASC
        '''
        df = pd.read_sql_query(query, conn, params=(symbol,))
        conn.close()
        
        if not df.empty:
            df['date'] = pd.to_datetime(df['date'])
            df = df.set_index('date')
            df.index.name = 'Date'
            # Capitalize columns to match expected format
            df.columns = [c.capitalize() for c in df.columns]
            
            # Filter for the requested period if needed, or just return all
            # Since we might have years of data, let's slice the tail based on 'days' roughly
            # But 'days' argument usually implies calendar days.
            if days:
                start_date = pd.Timestamp.now() - pd.Timedelta(days=days)
                df = df[df.index >= start_date]
                
        return df

    def clear_data(self):
        """Clear all data from the database."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Clear prices
        cursor.execute("DELETE FROM stock_prices")
        print(f"Deleted {cursor.rowcount} records from stock_prices.")
        
        # Clear state
        cursor.execute("DELETE FROM crossover_state")
        print(f"Deleted {cursor.rowcount} records from crossover_state.")
        
        conn.commit()
        conn.close()
