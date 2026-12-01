import logging
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)
DEFAULT_DB_PATH = "data/financial_etl.db"


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _none_if_na(value: Any , cast: Callable[[Any],Any]) -> Any:
    return None if pd.isna(value) else cast(value)


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS raw_prices (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker      TEXT,
                    trade_date  TEXT,
                    open        REAL,
                    high        REAL,
                    low         REAL,
                    close       REAL,
                    volume      INTEGER,
                    ingested_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clean_prices (
                    ticker       TEXT    NOT NULL,
                    trade_date   TEXT    NOT NULL,
                    open         REAL    NOT NULL,
                    high         REAL    NOT NULL,
                    low          REAL    NOT NULL,
                    close        REAL    NOT NULL,
                    volume       INTEGER NOT NULL,
                    daily_return REAL,
                    sma_20       REAL,
                    loaded_at    TEXT    NOT NULL,
                    PRIMARY KEY (ticker, trade_date),
                    CHECK (close > 0 AND high >= low)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS etl_run_logs (
                    run_id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_timestamp  TEXT    NOT NULL,
                    rows_extracted INTEGER NOT NULL,
                    rows_loaded    INTEGER NOT NULL,
                    rows_rejected  INTEGER NOT NULL,
                    status         TEXT    NOT NULL,
                    error_message  TEXT
                )
            """)
    logger.info(f"Database initialized at {db_path}")


def load_clean_prices(clean_df: pd.DataFrame, conn: sqlite3.Connection) -> int:
    if clean_df.empty:
        return 0

    loaded_at = _now_utc()
    rows = []
    for _, row in clean_df.iterrows():
        rows.append((
            str(row["ticker"]),
            str(row["trade_date"]),
            float(row["open"]),
            float(row["high"]),
            float(row["low"]),
            float(row["close"]),
            int(row["volume"]),
            _none_if_na(row["daily_return"], float),
            _none_if_na(row["sma_20"], float),
            loaded_at,
        ))

    sql = """
        INSERT INTO clean_prices (
            ticker, trade_date, open, high, low, close, volume,
            daily_return, sma_20, loaded_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (ticker, trade_date) DO UPDATE SET
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            volume = excluded.volume,
            -- never replace a stored indicator with NULL
            daily_return = COALESCE(excluded.daily_return, clean_prices.daily_return),
            sma_20 = COALESCE(excluded.sma_20, clean_prices.sma_20),
            loaded_at = excluded.loaded_at
    """
    cursor = conn.executemany(sql, rows)
    affected = cursor.rowcount
    logger.info(f"Upserted {affected} rows into clean_prices")
    return affected


def fetch_price_history(raw_df: pd.DataFrame, conn: sqlite3.Connection, lookback: int=19) -> pd.DataFrame:
    """Return stored closes that the indicators for raw_df depend on.

    For each ticker in raw_df: the `lookback` stored days before the batch's
    first date, plus any stored days inside the batch's date range (they fill
    in dates the batch itself rejects). lookback=19 covers the 20-day SMA.
    """
    columns = ["ticker", "trade_date", "close"]
    if raw_df.empty:
        return pd.DataFrame(columns=columns)

    keyed = raw_df.dropna(subset=["ticker", "trade_date"])
    frames = []
    for ticker, group in keyed.groupby("ticker"):
        first_date = str(group["trade_date"].min())
        last_date = str(group["trade_date"].max())
        before = conn.execute(
            """
            SELECT ticker, trade_date, close FROM clean_prices
            WHERE ticker = ? AND trade_date < ?
            ORDER BY trade_date DESC LIMIT ?
            """,
            (str(ticker), first_date, lookback),
        ).fetchall()
        inside = conn.execute(
            """
            SELECT ticker, trade_date, close FROM clean_prices
            WHERE ticker = ? AND trade_date BETWEEN ? AND ?
            """,
            (str(ticker), first_date, last_date),
        ).fetchall()
        rows = before + inside
        if rows:
            frames.append(pd.DataFrame(rows, columns=columns))

    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def load_raw_prices(raw_df: pd.DataFrame, conn: sqlite3.Connection) -> int:
    if raw_df.empty:
        return 0

    now = _now_utc()
    has_ingested = "ingested_at" in raw_df.columns
    rows = []
    for _, row in raw_df.iterrows():
        ingested_at = row["ingested_at"] if has_ingested and pd.notna(row["ingested_at"]) else now
        rows.append((
            _none_if_na(row["ticker"], str),
            _none_if_na(row["trade_date"], str),
            _none_if_na(row["open"], float),
            _none_if_na(row["high"], float),
            _none_if_na(row["low"], float),
            _none_if_na(row["close"], float),
            _none_if_na(row["volume"], int),
            ingested_at,
        ))

    sql = """
        INSERT INTO raw_prices (
            ticker, trade_date, open, high, low, close, volume, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    cursor = conn.executemany(sql, rows)
    affected = cursor.rowcount
    logger.info(f"Inserted {affected} rows into raw_prices")
    return affected


def log_etl_run(
        conn: sqlite3.Connection,       
        rows_extracted: int, 
        rows_loaded: int, 
        rows_rejected: int,
        status: str, 
        error_message: str | None=None) -> None:
    """จดผลของการรันหนึ่งรอบลง etl_run_logs"""
    sql = """
        INSERT INTO etl_run_logs (
            run_timestamp, rows_extracted, rows_loaded,
            rows_rejected, status, error_message
        ) VALUES (?, ?, ?, ?, ?, ?)
    """
    conn.execute(sql, (
        _now_utc(), rows_extracted, rows_loaded,
        rows_rejected, status, error_message,
    ))
    logger.info(
        f"Logged ETL run: status={status}, extracted={rows_extracted}, "
        f"loaded={rows_loaded}, rejected={rows_rejected}"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    test_db = "data/test_load.db"
    if os.path.exists(test_db):
        os.remove(test_db) 
    init_db(test_db)

    sample_clean = pd.DataFrame([
        {"ticker": "AAPL", "trade_date": "2026-11-01", "open": 100.0, "high": 105.0,
         "low": 99.0, "close": 100.0, "volume": 1000, "daily_return": None, "sma_20": None},
        {"ticker": "AAPL", "trade_date": "2026-11-02", "open": 101.0, "high": 110.0,
         "low": 100.0, "close": 105.0, "volume": 1200, "daily_return": 0.05, "sma_20": None},
    ])
    changed = sample_clean.copy()
    changed.loc[1, "close"] = 106.0  

    with closing(sqlite3.connect(test_db)) as conn:
        with conn:  # สำเร็จทั้งหมด หรือยกเลิกทั้งหมด
            r1 = load_clean_prices(sample_clean, conn)
            r2 = load_clean_prices(changed, conn)  # รันซ้ำรอบ 2
            log_etl_run(conn, 2, r2, 0, "SUCCESS")
        total = conn.execute("SELECT COUNT(*) FROM clean_prices").fetchone()[0]
        close = conn.execute(
            "SELECT close FROM clean_prices WHERE trade_date = '2026-11-02'"
        ).fetchone()[0]
    print(f"Run 1 affected: {r1}, Run 2 affected: {r2}, "
          f"Total rows: {total}, close on 11-02: {close}")