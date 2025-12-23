import sys
import os
import time
import pandas as pd
from datetime import datetime
import argparse

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from config import config
from data.fetcher import DataFetcher
from data.storage import Storage
from analysis.analyzer import Analyzer
from notification.notifier import Notifier

def main():
    parser = argparse.ArgumentParser(description="StockerHunter - Stock Price Monitor")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    parser.add_argument("--clear", action="store_true", help="Clear all historical data and exit")
    args = parser.parse_args()

    if not config:
        print("Error: Configuration could not be loaded.")
        sys.exit(1)

    print(f"Starting StockerHunter...")
    
    storage = Storage(config.db_path)
    
    # Check for clear command
    if args.clear:
        confirm = input("Are you sure you want to delete ALL historical data? (y/N): ")
        if confirm.lower() == 'y':
            storage.clear_data()
            print("Data cleared successfully.")
        else:
            print("Operation cancelled.")
        sys.exit(0)

    fetcher = DataFetcher(storage=storage)
    analyzer = Analyzer(config.moving_averages)
    notifier = Notifier(config.telegram_token, config.telegram_chat_id)

    # Fetch names
    print("Fetching stock names...")
    stock_names = fetcher.get_stock_names(config.stocks)
    print(f"Monitoring {len(config.stocks)} stocks: {', '.join([f'{s}({stock_names.get(s, s)})' for s in config.stocks])}")

    def format_price(price, ma_value):
        """
        Color code MA value:
        Red if MA > Price
        Green if MA < Price
        """
        if pd.isna(ma_value):
            return "NaN"
        
        val_str = f"{ma_value:.3f}"
        
        if ma_value > price:
            return f"\033[91m{val_str}\033[0m" # Red
        elif ma_value < price:
            return f"\033[92m{val_str}\033[0m" # Green
        else:
            return val_str

    def run_cycle():
        print(f"\n[{datetime.now()}] Running analysis cycle...")
        
        # 1. Fetch Data
        data = fetcher.fetch_data(config.stocks, period="6mo", interval=config.timeframe)
        
        for symbol, df in data.items():
            name = stock_names.get(symbol, symbol)
            print(f"Analyzing {symbol} ({name})...")
            
            # 2. Calculate MA
            df_ma = analyzer.calculate_ma(df)
            
            # 3. Check Crossover for each MA period
            print(f"  Recent 5 days history:")
            recent = df_ma.tail(5)
            
            # Manual printing for color coding
            # Header
            ma_cols = [ma for ma in config.moving_averages if f'MA_{ma}' in df_ma.columns]
            header = f"{'Date':<12} {'Close':<10}" + "".join([f"{f'MA_{ma}':<12}" for ma in ma_cols])
            print(header)
            
            for date, row in recent.iterrows():
                date_str = date.strftime('%Y-%m-%d')
                close_price = row['Close']
                
                line = f"{date_str:<12} {close_price:<10.3f}"
                
                for ma in ma_cols:
                    ma_val = row[f'MA_{ma}']
                    formatted_ma = format_price(close_price, ma_val)
                    # Adjust padding for ANSI codes (they add invisible characters)
                    # Simple padding won't work well with ANSI codes. 
                    # We need to pad the visible length.
                    # A hack is to pad the string BEFORE adding color, but we need color based on value.
                    # Or just use tabulate or manual spacing that is wide enough.
                    # Let's use a fixed width for the number part, then wrap in color.
                    
                    # Re-implement format_price to return (string, length) or just handle spacing here
                    if pd.isna(ma_val):
                        s = "NaN"
                        line += f"{s:<12}"
                    else:
                        s = f"{ma_val:.3f}"
                        if ma_val > close_price:
                            s_colored = f"\033[91m{s}\033[0m"
                        elif ma_val < close_price:
                            s_colored = f"\033[92m{s}\033[0m"
                        else:
                            s_colored = s
                        
                        # We want the visible part to take 12 chars. 
                        # s is the visible part.
                        padding = " " * (12 - len(s))
                        line += f"{s_colored}{padding}"
                
                print(line)

            print("-" * 30)

            for ma in config.moving_averages:
                # New Logic: Analyze Trend
                trend = analyzer.analyze_trend(df_ma, ma_period=ma)
                
                state = trend['state']
                run_days = trend['run_days']
                start_date = trend['start_date']
                is_crossover = trend['is_crossover']
                
                if state == 'unknown':
                    print(f"  MA{ma}: Not enough data")
                    continue
                
                # Check storage to see if we already alerted for THIS run
                stored_state = storage.get_state(symbol, ma)
                
                # Default values
                alerted = False
                
                if stored_state:
                    # If the start_date matches, we are in the same run
                    if stored_state['since_date'] == start_date:
                        alerted = bool(stored_state['alerted'])
                    else:
                        # New run detected (start_date changed)
                        alerted = False
                
                # Decision Logic
                should_alert = False
                alert_msg = ""
                
                # Condition: 
                # 1. Must be a crossover event (is_crossover=True)
                # 2. Must hold for >= 2 days (run_days >= 2)
                # 3. Must NOT have alerted for this run yet (alerted=False)
                
                if is_crossover and run_days >= 2 and not alerted:
                    should_alert = True
                    direction = "UP" if state == 'above' else "DOWN"
                    alert_msg = f"Price has crossed {direction} MA{ma} and held for {run_days} days (since {start_date})."
                
                # Update Storage
                # We update with the current state info. 
                # If we alert now, we set alerted=True.
                # If we already alerted, we keep alerted=True (passed in update_state)
                
                new_alert_status = alerted or should_alert
                storage.save_state(symbol, ma, state, start_date, new_alert_status)
                
                # Notify
                if should_alert:
                    # Only alert for MA5 as per user request
                    if ma == 5:
                        name = stock_names.get(symbol, symbol)
                        msg = f"*{symbol} {name}* ({config.timeframe})\n"
                        msg += f"MA{ma}: {alert_msg}\n"
                        msg += f"Price: {df_ma.iloc[-1]['Close']:.3f}"
                        
                        print(f"  -> ALERT: {msg}")
                        notifier.send_message(msg)
                    else:
                        print(f"  -> ALERT (Suppressed for MA{ma}): {alert_msg}")
                else:
                    # Info message
                    status_msg = f"{state} for {run_days} days"
                    if is_crossover:
                        status_msg += " (Crossover)"
                    if alerted:
                        status_msg += " [Alerted]"
                    print(f"  MA{ma}: {status_msg}")

        # Print Summary for MA5
        print("\n" + "="*30)
        print("MA5 Alert Summary:")
        print(f"{'Symbol':<10} {'Name':<10} {'Direction':<10} {'Since':<12} {'Days':<5} {'Weekly':<10}")
        print("-" * 65)
        
        for symbol in config.stocks:
            # Get state for MA5
            state_info = storage.get_state(symbol, 5)
            if state_info:
                state = state_info['state']
                since = state_info['since_date']
                name = stock_names.get(symbol, symbol)
                
                # Calculate duration
                try:
                    since_dt = datetime.strptime(since, "%Y-%m-%d")
                    days = (datetime.now() - since_dt).days + 1
                except:
                    days = "?"

                # Determine direction
                direction = "UP (上穿)" if state == 'above' else "DOWN (下穿)"
                
                # Color code direction
                if state == 'above':
                    direction = f"\033[91m{direction}\033[0m" # Red for Up
                else:
                    direction = f"\033[92m{direction}\033[0m" # Green for Down

                # Calculate Weekly Trend
                weekly_trend_str = "N/A"
                if symbol in data:
                    df_daily = data[symbol]
                    if not df_daily.empty:
                        # Resample to weekly (W-FRI to match market week ending Friday)
                        df_weekly = df_daily.resample('W-FRI').agg({
                            'Open': 'first',
                            'High': 'max',
                            'Low': 'min',
                            'Close': 'last',
                            'Volume': 'sum'
                        })
                        
                        # Fix: Drop empty weeks (NaN Close) to prevent MA gaps
                        # This works for holidays and data fetching gaps
                        df_weekly = df_weekly.dropna(subset=['Close'])
                        
                        # Calculate Weekly MA5
                        df_weekly['MA_5'] = df_weekly['Close'].rolling(window=5).mean()
                        
                        if len(df_weekly) > 0:
                            last_weekly = df_weekly.iloc[-1]
                            w_close = last_weekly['Close']
                            w_ma5 = last_weekly['MA_5']
                            
                            if pd.notna(w_ma5):
                                if w_close > w_ma5:
                                    weekly_trend_str = "\033[91mUP\033[0m"
                                elif w_close < w_ma5:
                                    weekly_trend_str = "\033[92mDOWN\033[0m"
                                else:
                                    weekly_trend_str = "FLAT"
                    
                print(f"{symbol:<10} {name:<10} {direction:<20} {since:<12} {days:<5} {weekly_trend_str:<10}")
        print("="*30)

        # Print Peak Analysis Summary
        print("\n" + "="*30)
        print(f"Peak Analysis (Last {config.peak_lookback_days} days):")
        print(f"{'Symbol':<10} {'Name':<10} {'Peak Price':<12} {'Peak Date':<12} {'Drop %':<8}")
        print("-" * 55)
        
        for symbol in config.stocks:
            if symbol in data:
                df = data[symbol]
                # Calculate MA first to ensure we have the same DF processing if needed, 
                # but find_nearest_peak uses 'Close' column which is in raw df too.
                # However, df in data map is raw. Analyzer methods expect df.
                
                peak_info = analyzer.find_nearest_peak(df, days=config.peak_lookback_days)
                
                if peak_info:
                    name = stock_names.get(symbol, symbol)
                    peak_price = peak_info['peak_price']
                    peak_date = peak_info['peak_date']
                    drop_pct = peak_info['drawdown'] * 100
                    
                    # Color code drop %
                    # Green for drop (good for buying?), Red for drop (bad?)
                    # Usually green means price up, red means price down in China.
                    # Here it's a drop, so it's a negative change. 
                    # In China, Green = Down.
                    drop_str = f"{drop_pct:.2f}%"
                    if drop_pct < 0:
                        drop_str = f"\033[92m{drop_str}\033[0m"
                        
                    print(f"{symbol:<10} {name:<10} {peak_price:<12.3f} {peak_date:<12} {drop_str:<8}")
                else:
                    # No peak found (maybe current is high)
                    pass
        print("="*30)

    if args.once:
        run_cycle()
    else:
        # Simple scheduler: run every hour (or day, depending on needs)
        # For a real app, use a proper scheduler library or cron
        print("Running in loop mode (Ctrl+C to stop)")
        try:
            while True:
                run_cycle()
                # Sleep for configured interval
                print(f"Sleeping for {config.run_interval} seconds...")
                time.sleep(config.run_interval) 
        except KeyboardInterrupt:
            print("\nStopping StockerHunter.")

if __name__ == "__main__":
    main()
