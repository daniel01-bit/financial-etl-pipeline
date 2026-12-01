import sqlite3
from contextlib import closing

import pandas as pd
import pytest

from src.load import init_db, load_clean_prices, log_etl_run
from src.report import (
    indexed_close,
    latest_per_ticker,
    move_pct,
    read_prices,
    read_runs,
)


def _prices():
    return pd.DataFrame([
        {"ticker": "AAPL", "trade_date": "2026-11-01", "close": 100.0},
        {"ticker": "AAPL", "trade_date": "2026-11-05", "close": 110.0},
        {"ticker": "AAPL", "trade_date": "2026-11-10", "close": 121.0},
        {"ticker": "BBL.BK", "trade_date": "2026-11-09", "close": 150.0},
        {"ticker": "BBL.BK", "trade_date": "2026-11-10", "close": 147.0},
    ])


def test_latest_per_ticker_takes_last_day_and_counts_days():
    df = _prices().assign(daily_return=None, sma_20=None)
    out = latest_per_ticker(df)
    assert out["ticker"].tolist() == ["AAPL", "BBL.BK"]
    assert out["close"].tolist() == [121.0, 147.0]
    assert out["days"].tolist() == [3, 2]


def test_indexed_close_starts_each_ticker_at_100():
    out = indexed_close(_prices())
    first = out.groupby("ticker")["index"].first()
    assert first.tolist() == [100.0, 100.0]
    assert out["index"].iloc[2] == pytest.approx(121.0)


def test_move_pct_uses_close_seven_days_back_and_sorts_by_size():
    out = move_pct(_prices(), days=7)
    # AAPL: 2026-11-10 vs last close on or before 2026-11-03 (100) -> +21%
    # BBL.BK: no close 7 days back -> first stored close (150) -> -2%
    assert out["ticker"].tolist() == ["AAPL", "BBL.BK"]
    assert out["move_pct"].tolist() == pytest.approx([21.0, -2.0])


def test_empty_inputs_return_empty_frames():
    empty = pd.DataFrame(columns=["ticker", "trade_date", "close"])
    assert latest_per_ticker(empty).empty
    assert indexed_close(empty).empty
    assert move_pct(empty).empty


def test_read_prices_filters_tickers_and_read_runs_is_newest_first(tmp_path):
    db = str(tmp_path / "t.db")
    init_db(db)
    rows = _prices().assign(open=1.0, high=200.0, low=0.5, volume=10,
                            daily_return=None, sma_20=None)
    with closing(sqlite3.connect(db)) as conn:
        with conn:
            load_clean_prices(rows, conn)
            log_etl_run(conn, 5, 5, 0, status="SUCCESS")
            log_etl_run(conn, 0, 0, 0, status="FAILED", error_message="boom")

    assert set(read_prices(db)["ticker"]) == {"AAPL", "BBL.BK"}
    assert read_prices(db, ["BBL.BK"])["ticker"].unique().tolist() == ["BBL.BK"]
    assert read_runs(db)["status"].tolist() == ["FAILED", "SUCCESS"]
