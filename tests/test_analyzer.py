import sys
import os
import pandas as pd
import pytest
from datetime import datetime, timedelta

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from analysis.analyzer import Analyzer

class TestAnalyzer:
    @pytest.fixture
    def sample_data(self):
        # Create a sample DataFrame with 10 days of data
        dates = pd.date_range(start='2023-01-01', periods=10)
        # Prices that will result in MA5 being calculable from day 5
        # Day 1-5: 10, 10, 10, 10, 10 -> MA5 = 10
        # Day 6: 20 -> MA5 = (10*4 + 20)/5 = 12. Price 20 > 12 (Above)
        # Day 7: 5 -> MA5 = (10*3 + 20 + 5)/5 = 11. Price 5 < 11 (Below)
        prices = [10, 10, 10, 10, 10, 20, 5, 10, 10, 10]
        df = pd.DataFrame({'Close': prices}, index=dates)
        return df

    def test_calculate_ma(self, sample_data):
        analyzer = Analyzer(moving_averages=[5])
        df_ma = analyzer.calculate_ma(sample_data)
        
        assert 'MA_5' in df_ma.columns
        # First 4 values should be NaN
        assert pd.isna(df_ma['MA_5'].iloc[3])
        # 5th value should be 10.0
        assert df_ma['MA_5'].iloc[4] == 10.0
        # 6th value: (10+10+10+10+20)/5 = 12.0
        assert df_ma['MA_5'].iloc[5] == 12.0

    def test_check_crossover(self, sample_data):
        analyzer = Analyzer(moving_averages=[5])
        df_ma = analyzer.calculate_ma(sample_data)
        
        # Test "Above" case (Day 6)
        # We need to slice the dataframe to simulate "latest date is Day 6"
        df_day6 = df_ma.iloc[:6]
        state, date_str = analyzer.check_crossover(df_day6, ma_period=5)
        assert state == 'above'
        assert date_str == '2023-01-06'

        # Test "Below" case (Day 7)
        df_day7 = df_ma.iloc[:7]
        state, date_str = analyzer.check_crossover(df_day7, ma_period=5)
        assert state == 'below'
        assert date_str == '2023-01-07'

    def test_analyze_holding_first_time(self):
        analyzer = Analyzer()
        # No stored state
        result = analyzer.analyze_holding('above', '2023-01-01', None)
        assert result['alert'] is False

    def test_analyze_holding_same_state_different_date(self):
        analyzer = Analyzer()
        stored_state = {
            'state': 'above',
            'since_date': '2023-01-01',
            'last_check_date': '2023-01-01'
        }
        # Current date is different, state is same -> Holding
        result = analyzer.analyze_holding('above', '2023-01-02', stored_state)
        assert result['alert'] is True
        assert "Price has been above MA for 2+ periods" in result['message']

    def test_analyze_holding_same_state_same_date(self):
        analyzer = Analyzer()
        stored_state = {
            'state': 'above',
            'since_date': '2023-01-01',
            'last_check_date': '2023-01-02'
        }
        # Already checked today
        result = analyzer.analyze_holding('above', '2023-01-02', stored_state)
        assert result['alert'] is False

    def test_analyze_holding_state_change(self):
        analyzer = Analyzer()
        stored_state = {
            'state': 'below',
            'since_date': '2023-01-01',
            'last_check_date': '2023-01-01'
        }
        # State changed to above
        result = analyzer.analyze_holding('above', '2023-01-02', stored_state)
        assert result['alert'] is False
