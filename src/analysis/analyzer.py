import pandas as pd
from typing import List, Dict, Any, Tuple
from datetime import datetime, timedelta

class Analyzer:
    def __init__(self, moving_averages: List[int] = [5, 10, 20, 30]):
        self.moving_averages = moving_averages

    def calculate_ma(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates Moving Averages for the given DataFrame.
        """
        df = df.copy()
        df = df.sort_index()
        for ma in self.moving_averages:
            df[f'MA_{ma}'] = df['Close'].rolling(window=ma).mean()
        return df

    def find_nearest_peak(self, df: pd.DataFrame, days: int = 60) -> Dict[str, Any]:
        """
        Find the absolute peak (highest High) within the last `days`.
        Returns a dict with peak price, date, and drawdown.
        """
        if df.empty:
            return {}
            
        # Filter for the last 'days'
        cutoff_date = df.index[-1] - timedelta(days=days)
        df_window = df[df.index > cutoff_date]
        
        if df_window.empty:
            return {}
            
        # Find the absolute max Close in the window
        peak_price = df_window['Close'].max()
        peak_date = df_window['Close'].idxmax()
        
        current_price = df.iloc[-1]['Close']
        drawdown = (current_price - peak_price) / peak_price
        
        return {
            'peak_price': peak_price,
            'peak_date': peak_date.strftime("%Y-%m-%d"),
            'current_price': current_price,
            'drawdown': drawdown,
            'days_since_peak': (df.index[-1] - peak_date).days
        }
            
        return {}

    def analyze_trend(self, df: pd.DataFrame, ma_period: int = 5) -> Dict[str, Any]:
        """
        Analyzes the trend for the given MA period.
        
        Returns:
            Dictionary containing:
            - state: 'above' or 'below' (current)
            - run_days: Number of consecutive days in this state (including today)
            - start_date: Date when this run started
            - is_crossover: True if the run was preceded by the opposite state
        """
        result = {
            'state': 'unknown',
            'run_days': 0,
            'start_date': None,
            'is_crossover': False
        }
        
        ma_col = f'MA_{ma_period}'
        if df.empty or ma_col not in df.columns:
            return result
            
        # Filter out rows where MA is NaN
        valid_df = df.dropna(subset=[ma_col])
        if valid_df.empty:
            return result
            
        # Determine state for each day
        # True if Close > MA, False if Close < MA
        # We use a tolerance? No, strict inequality.
        states = valid_df['Close'] > valid_df[ma_col]
        
        # Get latest state
        current_is_above = states.iloc[-1]
        current_state = 'above' if current_is_above else 'below'
        result['state'] = current_state
        
        # Calculate run length backwards
        run_days = 0
        start_date = valid_df.index[-1]
        
        # Iterate backwards
        for i in range(len(states) - 1, -1, -1):
            if states.iloc[i] == current_is_above:
                run_days += 1
                start_date = valid_df.index[i]
            else:
                # Found the crossover point (the day before the run started)
                result['is_crossover'] = True
                break
        
        result['run_days'] = run_days
        result['start_date'] = start_date.strftime("%Y-%m-%d")
        
        # If we reached the beginning of the data without a crossover, 
        # is_crossover is False (we don't know if it crossed before the data started)
        
        return result
