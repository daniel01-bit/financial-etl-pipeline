import sqlite3
from contextlib import closing

import pandas as pd
import pytest

from src.load import init_db, load_clean_prices, log_etl_run


@pytest.fixture
def db_conn(tmp_path):

    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as conn :
        yield conn

def _make_clean_df(close_day2=105.0):
    return pd.DataFrame([
        {
             "ticker": "AAPL", "trade_date": "2026-11-01",
            "open": 100.0, "high": 105.0, "low": 99.0, "close": 100.0,
            "volume": 1000, "daily_return": None, "sma_20": None,
        },
        {
            "ticker": "AAPL", "trade_date": "2026-11-02",
            "open": 101.0, "high": 110.0, "low": 100.0, "close": close_day2,
            "volume": 1200, "daily_return": 0.05, "sma_20": None,
        },
    ])

def test_load_clean_prices_idempotent_and_upserts(db_conn):
    with db_conn:
        load_clean_prices(_make_clean_df(close_day2=105.0), db_conn)
        load_clean_prices(_make_clean_df(close_day2=106.5), db_conn)
    total = db_conn.execute("SELECT COUNT(*) FROM clean_prices").fetchone()[0]
    updated_close = db_conn.execute(
        "SELECT close FROM clean_prices WHERE ticker = 'AAPL' AND trade_date = '2026-11-02'"
    ).fetchone()[0]

    assert total == 2
    assert updated_close == pytest.approx(106.5)

def test_check_constraint_blocks_negative_close(db_conn):
    bad_df = pd.DataFrame([{
        "ticker": "AAPL", "trade_date": "2026-11-03",
        "open": 100.0, "high": 105.0, "low": 99.0, "close": -5.0,
        "volume": 1000, "daily_return": None, "sma_20": None,
    }])

    with pytest.raises(sqlite3.IntegrityError):
        with db_conn:
            load_clean_prices(bad_df, db_conn)


def test_log_etl_run_records_success_and_failed(db_conn):
    with db_conn:
        log_etl_run(db_conn, 10, 8, 2, status="SUCCESS")
        log_etl_run(db_conn, 0, 0, 0, status="FAILED", error_message="API timeout")

    rows = db_conn.execute(
        "SELECT status, rows_loaded, error_message FROM etl_run_logs ORDER BY run_id"
    ).fetchall()

    assert rows == [
        ("SUCCESS", 8, None),
        ("FAILED", 0, "API timeout"),
    ]