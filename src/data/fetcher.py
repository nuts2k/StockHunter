import requests
import akshare as ak
import pandas as pd
from typing import List, Dict, Optional
from datetime import datetime, timedelta
import sqlite3

class DataFetcher:
    def __init__(self, storage=None):
        self.storage = storage

    def _get_sina_prefix(self, symbol: str) -> str:
        if symbol.startswith('6') or symbol.startswith('5'):
            return f"sh{symbol}"
        elif symbol.startswith('0') or symbol.startswith('3') or symbol.startswith('1'):
            return f"sz{symbol}"
        elif symbol.startswith('4') or symbol.startswith('8'):
            return f"bj{symbol}"
        return symbol

    def _fetch_realtime_sina(self, symbol: str) -> Optional[Dict]:
        """Fetch real-time data from Sina for a single symbol."""
        sina_symbol = self._get_sina_prefix(symbol)
        url = f"http://hq.sinajs.cn/list={sina_symbol}"
        headers = {"Referer": "https://finance.sina.com.cn/"}
        try:
            resp = requests.get(url, headers=headers, timeout=5)
            if resp.status_code == 200:
                content = resp.text
                if '="' in content:
                    data_str = content.split('="')[1].split('";')[0]
                    parts = data_str.split(',')
                    if len(parts) > 30:
                        # Parse based on Sina format
                        # 0: name, 1: open, 2: prev_close, 3: current, 4: high, 5: low, 8: volume, 30: date, 31: time
                        return {
                            "Name": parts[0],
                            "Date": parts[30],
                            "Open": float(parts[1]),
                            "High": float(parts[4]),
                            "Low": float(parts[5]),
                            "Close": float(parts[3]),
                            "Volume": float(parts[8])
                        }
        except Exception as e:
            print(f"  Real-time fetch failed for {symbol}: {e}")
        return None

    def get_stock_names(self, symbols: List[str]) -> Dict[str, str]:
        """Fetch Chinese names for the given symbols."""
        names = {}
        for symbol in symbols:
            # Use Sina real-time API as it's fast and contains the name
            data = self._fetch_realtime_sina(symbol)
            if data and 'Name' in data:
                names[symbol] = data['Name']
            else:
                names[symbol] = symbol # Fallback to symbol
        return names

    def fetch_data(self, symbols: List[str], period: str = "1y", interval: str = "1d") -> Dict[str, pd.DataFrame]:
        """
        Fetches historical data for the given symbols using AkShare.
        Uses incremental fetching if storage is available.
        """
        if not symbols:
            return {}

        data = {}
        
        # Calculate target end date (today)
        end_date = datetime.now()
        end_date_str = end_date.strftime("%Y%m%d")
        current_date_str = end_date.strftime("%Y-%m-%d")
        
        for symbol in symbols:
            try:
                print(f"Fetching data for {symbol}...")
                
                # Determine start date for fetching
                start_date_fetch = None
                
                if self.storage:
                    latest_record = self.storage.get_latest_record(symbol)
                    
                    if latest_record:
                        latest_date_str = latest_record['date']
                        updated_at_str = latest_record['updated_at']
                        
                        latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")
                        
                        # Smart Update Logic
                        # Check if the latest data is "finalized" (fetched after 15:30 on that day)
                        is_finalized = False
                        
                        if updated_at_str:
                            try:
                                updated_at = datetime.strptime(updated_at_str, "%Y-%m-%d %H:%M:%S")
                                # Market close threshold: latest_date at 15:30
                                market_close_threshold = latest_date.replace(hour=15, minute=30, second=0)
                                
                                if updated_at > market_close_threshold:
                                    is_finalized = True
                            except ValueError:
                                pass # Invalid timestamp format, assume not finalized
                        
                        if is_finalized:
                            # Even if finalized, we fetch the overlap day to check for adjustments (splits/dividends)
                            start_date_fetch = latest_date
                            print(f"  Cache to {latest_date_str} (fetched at {updated_at_str}). Fetching from {start_date_fetch.strftime('%Y-%m-%d')} for overlap check...")
                        else:
                            # If not finalized, re-fetch the last day to ensure it's a Close price
                            start_date_fetch = latest_date
                            print(f"  Cache needs update ({latest_date_str}, fetched at {updated_at_str or 'N/A'}). Re-fetching from {start_date_fetch.strftime('%Y-%m-%d')}...")
                            
                    else:
                        print("  No cached data found. Fetching full history...")
                
                # If no start date determined (no cache), use period
                if not start_date_fetch:
                    if period == "1y":
                        start_date_fetch = end_date - timedelta(days=365)
                    elif period == "6mo":
                        start_date_fetch = end_date - timedelta(days=180)
                    elif period == "3mo":
                        start_date_fetch = end_date - timedelta(days=90)
                    else:
                        start_date_fetch = end_date - timedelta(days=365)
                
                start_date_str = start_date_fetch.strftime("%Y%m%d")
                
                # Only fetch if start_date <= end_date
                df_new = None
                
                # Flag to force full re-fetch if adjustment detected
                force_full_refetch = False
                
                if start_date_fetch <= end_date:
                    # Fetch Logic (Same as before but with dynamic start_date)
                    # Strategy 1: Stock (EastMoney)
                    try:
                        df_new = ak.stock_zh_a_hist(symbol=symbol, period="daily", start_date=start_date_str, end_date=end_date_str, adjust="qfq")
                        if df_new is not None and not df_new.empty:
                            rename_map = {
                                "日期": "Date", "开盘": "Open", "收盘": "Close", 
                                "最高": "High", "最低": "Low", "成交量": "Volume"
                            }
                            df_new = df_new.rename(columns=rename_map)
                    except Exception:
                        # Strategy 2: Stock (Sina)
                        try:
                            sina_symbol = self._get_sina_prefix(symbol)
                            df_new = ak.stock_zh_a_daily(symbol=sina_symbol, start_date=start_date_str, end_date=end_date_str, adjust="qfq")
                            if df_new is not None and not df_new.empty:
                                rename_map = {
                                    "date": "Date", "open": "Open", "close": "Close", 
                                    "high": "High", "low": "Low", "volume": "Volume"
                                }
                                df_new = df_new.rename(columns=rename_map)
                        except Exception:
                            # Strategy 3: Tencent Stock (QFQ) - Good fallback for ETFs when EM blocked
                            try:
                                tx_symbol = self._get_sina_prefix(symbol) # Tencent uses same sh/sz prefix
                                df_new = ak.stock_zh_a_hist_tx(symbol=tx_symbol, start_date=start_date_str, end_date=end_date_str, adjust="qfq")
                                if df_new is not None and not df_new.empty:
                                    # Tencent cols: date, open, close, high, low, amount (which is Vol/100)
                                    df_new = df_new.rename(columns={
                                        "date": "Date", "open": "Open", "close": "Close",
                                        "high": "High", "low": "Low", "amount": "Volume"
                                    })
                                    # Convert Hands to Shares
                                    df_new["Volume"] = df_new["Volume"] * 100
                            except Exception:
                                pass

                            if df_new is None or df_new.empty:
                                # Strategy 4: ETF (EastMoney)
                                try:
                                    df_new = ak.fund_etf_hist_em(symbol=symbol, period="daily", start_date=start_date_str, end_date=end_date_str, adjust="qfq")
                                    if df_new is not None and not df_new.empty:
                                        rename_map = {
                                            "date": "Date", "open": "Open", "close": "Close", 
                                            "high": "High", "low": "Low", "volume": "Volume"
                                        }
                                        df_new = df_new.rename(columns=rename_map)
                                        if "Date" in df_new.columns:
                                            df_new["Date"] = pd.to_datetime(df_new["Date"])
                                            mask = (df_new["Date"] >= pd.to_datetime(start_date_str)) & (df_new["Date"] <= pd.to_datetime(end_date_str))
                                            df_new = df_new.loc[mask]
                                except Exception:
                                    pass

                # Process new data
                if df_new is not None and not df_new.empty:
                    required_cols = ["Date", "Open", "High", "Low", "Close", "Volume"]
                    if all(col in df_new.columns for col in required_cols):
                        df_new = df_new[required_cols]
                        if not pd.api.types.is_datetime64_any_dtype(df_new["Date"]):
                            df_new["Date"] = pd.to_datetime(df_new["Date"])
                        df_new = df_new.set_index("Date")
                        
                        # Adjustment Check (Fuquan)
                        if self.storage:
                            latest_record = self.storage.get_latest_record(symbol)
                            if latest_record and 'close' in latest_record:
                                cached_date = datetime.strptime(latest_record['date'], "%Y-%m-%d")
                                if cached_date in df_new.index:
                                    cached_close = latest_record['close']
                                    new_close = df_new.loc[cached_date]['Close']
                                    
                                    # Calculate difference percentage
                                    diff_pct = abs(new_close - cached_close) / cached_close
                                    
                                    if diff_pct > 0.001: # 0.1% tolerance
                                        print(f"  [ADJUSTMENT DETECTED] Price mismatch on {latest_record['date']}: Cached={cached_close}, New={new_close} (Diff: {diff_pct:.2%})")
                                        print(f"  This indicates a split/dividend or data correction. Triggering FULL re-fetch...")
                                        
                                        # Clear cache for this symbol (we simulate by just not using it, 
                                        # but better to clear it to avoid mixing)
                                        # Currently Storage doesn't have clear_symbol method.
                                        # We can just ignore current df_new, and re-run fetch with start_date calculated from period.
                                        force_full_refetch = True
                                        
                        if force_full_refetch:
                            # Re-calculate start date for full period
                            if period == "1y":
                                full_start = end_date - timedelta(days=365)
                            elif period == "6mo":
                                full_start = end_date - timedelta(days=180)
                            elif period == "3mo":
                                full_start = end_date - timedelta(days=90)
                            else:
                                full_start = end_date - timedelta(days=365)
                                
                            start_date_str = full_start.strftime("%Y%m%d")
                            print(f"  Re-fetching full history from {start_date_str}...")
                            
                            # Re-run fetch logic (copy-paste is bad, but for now we loop or recurse? 
                            # Simplest: just update df_new with full fetch here by resetting start_date_str and looping?
                            # No, logic is linear. Better to just re-execute fetch call?
                            # Or just re-execute the API calls here.
                            
                            # Let's just re-execute API calls with new start_date_str
                            # Strategy 1, 2, 3, 4 again... (Refactor into helper method would be better but let's stick to inline for now to minimize changes)
                            # Actually, we can use a loop or just copy the block. 
                            # To be safe and clean, let's call self.fetch_data recursively? 
                            # But we need to CLEAR storage first or tell it to invalid cache.
                            
                            # Better approach: Delete from DB then recurse?
                            conn = sqlite3.connect(self.storage.db_path)
                            cursor = conn.cursor()
                            cursor.execute("DELETE FROM stock_prices WHERE symbol = ?", (symbol,))
                            conn.commit()
                            conn.close()
                            print(f"  Cleared cache for {symbol}.")
                            
                            # Recurse (will now find no cache)
                            # Return the result of the new call, merging into current 'data' dict
                            # But we are in a loop for symbols.
                            # Just continue? No, we need the data NOW.
                            # We can just call fetch_data for this single symbol.
                            new_data = self.fetch_data([symbol], period, interval)
                            if symbol in new_data:
                                data[symbol] = new_data[symbol]
                            continue # Skip the rest of processing for this symbol loop iteration
                        
                        # Save new data to storage
                        if self.storage and not force_full_refetch:
                            print(f"  Saving {len(df_new)} new records to cache...")
                            self.storage.save_prices(symbol, df_new)
                
                # Retrieve full dataset from storage (or use what we just fetched if no storage)
                if self.storage:
                    # Get data for the requested period (e.g., 365 days)
                    # We need enough data for MA calculation
                    days_needed = 365
                    if period == "6mo": days_needed = 180
                    elif period == "3mo": days_needed = 90
                    
                    df_full = self.storage.get_prices(symbol, days=days_needed)
                else:
                    df_full = df_new

                if df_full is not None and not df_full.empty:
                    # Check if today is missing and append real-time data
                    # Note: We don't save real-time data to DB to avoid partial/changing data. 
                    # We only save historical (closed) data.
                    last_date = df_full.index[-1].strftime("%Y-%m-%d")
                    if last_date != current_date_str:
                        print(f"  Latest cached/fetched data is {last_date}, checking real-time data...")
                        rt_data = self._fetch_realtime_sina(symbol)
                        if rt_data and rt_data['Date'] == current_date_str:
                            rt_df = pd.DataFrame([rt_data])
                            rt_df["Date"] = pd.to_datetime(rt_df["Date"])
                            rt_df = rt_df.set_index("Date")
                            df_full = pd.concat([df_full, rt_df])
                            print(f"  Appended real-time data: Close={rt_data['Close']}")
                    
                    data[symbol] = df_full
                else:
                    print(f"  No data available for {symbol}")
                    
            except Exception as e:
                print(f"Error processing {symbol}: {e}")

        return data
