# StockerHunter

StockerHunter is a Python-based stock price monitor and analysis tool, specifically designed for tracking ETFs and Stocks in the A-share and HK markets (via Stock Connect).

## Features

- **Real-time Monitoring**: Fetches latest prices for configured stocks.
- **Moving Average Analysis**: Calculates MA5, MA10, MA20, MA30.
- **Trend Detection**:
    - Detects Crossovers (Golden Cross / Death Cross) logic (Must hold for 2 days).
    - Weekly Trend Analysis.
- **Peak Drawdown**: Tracks drawdown from the peak price in the last N days.
- **Notifications**: Sends alerts to Telegram when key events (e.g., MA5 crossover) occur.
- **Robust Data Fetching**:
    - uses `akshare` with multiple fallback strategies (EastMoney, Sina, Tencent).
    - **Strict QFQ**: Prioritizes Forward Adjusted prices to handle splits/dividends correctly.
    - **Smart Caching**: Incremental updates to minimize API calls.

## Installation

1.  Clone the repository:
    ```bash
    git clone https://github.com/yourusername/StockerHunter.git
    cd StockerHunter
    ```

2.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    ```

## Configuration

1.  Copy the example config:
    ```bash
    cp config.example.yaml config.yaml
    ```

2.  Edit `config.yaml` to add your:
    - Telegram Bot Token
    - Chat ID
    - List of stocks to monitor

## Usage

Run the monitor (starts an infinite loop):
```bash
python3 main.py
```

Run once and exit (for testing or cron jobs):
```bash
python3 main.py --once
```

Clear all historical data:
```bash
python3 main.py --clear
```

## Data Sources

- **AkShare**: Main data interface.
- **Tencent Stock API**: Primary source for strictly adjusted (QFQ) data.
- **Sina HQ**: Real-time intraday data.

## License

MIT
