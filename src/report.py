

import sqlite3
from contextlib import closing
from datetime import timedelta

import pandas as pd

PRICE_COLUMNS = ["ticker", "trade_date", "open", "high", "low", "close",
                 "volume", "daily_return", "sma_20"]
RUN_COLUMNS = ["run_id", "run_timestamp", "rows_extracted", "rows_loaded",
               "rows_rejected", "status", "error_message"]


def read_prices(db_path: str, tickers: list[str] | None = None) -> pd.DataFrame:
   
    sql = f"SELECT {', '.join(PRICE_COLUMNS)} FROM clean_prices"
    params: list[str] = []
    if tickers:
        sql += f" WHERE ticker IN ({', '.join('?' for _ in tickers)})"
        params = list(tickers)
    sql += " ORDER BY ticker, trade_date"
    with closing(sqlite3.connect(db_path)) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def read_runs(db_path: str, limit: int = 20) -> pd.DataFrame:
    
    sql = f"SELECT {', '.join(RUN_COLUMNS)} FROM etl_run_logs ORDER BY run_id DESC LIMIT ?"
    with closing(sqlite3.connect(db_path)) as conn:
        return pd.read_sql_query(sql, conn, params=[limit])


def latest_per_ticker(prices: pd.DataFrame) -> pd.DataFrame:
    
    if prices.empty:
        return pd.DataFrame(columns=["ticker", "trade_date", "close", "daily_return",
                                     "sma_20", "days"])
    ordered = prices.sort_values(["ticker", "trade_date"])
    last = ordered.groupby("ticker", as_index=False).tail(1).copy()
    last["days"] = last["ticker"].map(ordered.groupby("ticker").size())
    cols = ["ticker", "trade_date", "close", "daily_return", "sma_20", "days"]
    return last[cols].reset_index(drop=True)


def indexed_close(prices: pd.DataFrame) -> pd.DataFrame:
    
    if prices.empty:
        return pd.DataFrame(columns=["ticker", "trade_date", "index"])
    ordered = prices.sort_values(["ticker", "trade_date"])
    first = ordered.groupby("ticker")["close"].transform("first")
    out = ordered[["ticker", "trade_date"]].copy()
    out["index"] = ordered["close"] / first * 100
    return out.reset_index(drop=True)


def move_pct(prices: pd.DataFrame, days: int = 7) -> pd.DataFrame:
    
    rows = []
    for ticker, g in prices.sort_values("trade_date").groupby("ticker"):
        dates = pd.to_datetime(g["trade_date"])
        closes = g["close"].to_numpy()
        if len(closes) < 2:
            continue
        older = g[dates <= dates.iloc[-1] - timedelta(days=days)]
        start = float(older["close"].iloc[-1]) if len(older) else float(closes[0])
        if start > 0:
            rows.append({"ticker": ticker, "move_pct": (float(closes[-1]) / start - 1) * 100})
    out = pd.DataFrame(rows, columns=["ticker", "move_pct"])
    return out.reindex(out["move_pct"].abs().sort_values(ascending=False).index).reset_index(drop=True)
