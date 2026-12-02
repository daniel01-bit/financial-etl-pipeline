import logging
import os
import time
from collections.abc import Callable
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_SECONDS = 1.0

def to_trade_date(series: pd.Series) -> pd.Series:
    s = pd.to_datetime(series)
    if s.dt.tz is not None :
        s = s.dt.tz_localize(None)
    return s.dt.strftime("%Y-%m-%d")

def _fetch_history(ticker: str , period: str) -> pd.DataFrame :
    for attempt in range(1,MAX_RETRIES+1) :
        try:
            # auto_adjust=False keeps the real traded prices. The default
            # (True) back-adjusts all past prices after each dividend, so
            # rows already stored would no longer match new batches.
            return yf.Ticker(ticker).history(period=period, auto_adjust=False)
        except Exception as e :
            if attempt == MAX_RETRIES:
                raise
            wait = BACKOFF_SECONDS  * 2 ** (attempt - 1)
            logger.warning(f"{ticker} attempt {attempt} failed: {e}; retry in {wait}s")
            time.sleep(wait)
def extract_stock_data(
    tickers: list[str],
    period: str = "1mo",
    on_progress: Callable[[int, int, str], None] | None = None,
) -> pd.DataFrame:
    """on_progress(done, total, ticker) is called after each ticker, success or not."""
    all_data =[]

    for i, ticker in enumerate(tickers, start=1):
        try :
            logger.info(f"Fetching {ticker}:")
            df = _fetch_history(ticker,period)
            if df.empty:
                logger.warning(f"No data found for {ticker}")
                continue
            df = df.reset_index()
            df = df[["Date", "Open", "High", "Low", "Close", "Volume"]].copy()
            df = df.rename(columns={
                        "Date": "trade_date",
                        "Open": "open",
                        "High": "high",
                        "Low": "low",
                        "Close": "close",
                        "Volume": "volume",
                    })
            df["trade_date"] = to_trade_date(df["trade_date"])
            df["ticker"] = ticker
            df["ingested_at"] = datetime.now(timezone.utc).isoformat()
            all_data.append(df)
            logger.info(f"Fetched {len(df)} rows for {ticker}")  
        except Exception :
            logger.exception(f"Error fetching {ticker}")
        finally:
            if on_progress:
                on_progress(i, len(tickers), ticker)

    if all_data :
        return pd.concat(all_data,ignore_index=True)
    else :
        logger.warning("No data extracted for any ticker.")
        return pd.DataFrame()
    
if __name__ == "__main__":
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(
        filename="logs/etl.log",
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )
    sample_tickers = ["AAPL", "MSFT", "BBL.BK", "INVALID123"]
    result = extract_stock_data(sample_tickers, period="1mo")
    print(result.head())
    print(f"Total rows: {len(result)}")
    
     