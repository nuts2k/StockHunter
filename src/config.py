import yaml
import os

class Config:
    def __init__(self, config_path="config.yaml"):
        self.config_path = config_path
        self.config = self._load_config()

    def _load_config(self):
        if not os.path.exists(self.config_path):
            raise FileNotFoundError(f"Config file not found at {self.config_path}")
        
        with open(self.config_path, 'r') as f:
            return yaml.safe_load(f)

    @property
    def stocks(self):
        return [s['symbol'] for s in self.config.get('stocks', []) if s.get('enabled', True)]

    @property
    def timeframe(self):
        return self.config.get('timeframe', '1d')

    @property
    def moving_averages(self):
        return self.config.get('moving_averages', [5, 10, 20, 30])

    @property
    def telegram_token(self):
        return self.config.get('telegram', {}).get('bot_token')

    @property
    def telegram_chat_id(self):
        return self.config.get('telegram', {}).get('chat_id')

    @property
    def run_interval(self):
        return self.config.get('run_interval', 3600)

    @property
    def peak_lookback_days(self):
        return self.config.get('peak_lookback_days', 60)

    @property
    def db_path(self):
        return self.config.get('database', {}).get('path', 'stocker_hunter.db')

# Global config instance
try:
    config = Config()
except FileNotFoundError:
    config = None

