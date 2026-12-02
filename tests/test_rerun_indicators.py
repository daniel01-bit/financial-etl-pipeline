"""Regression: re-running over overlapping dates must not erase indicators.

Before the fix, the first row of every batch got daily_return = NULL (no prior
day inside the batch) and the upsert wrote that NULL over the correct value
already stored in clean_prices. sma_20 had the same problem for the first 19
rows of a batch.
"""
import sqlite3
from contextlib import closing

import pandas as pd
import pytest

import main
from src.transform import transform_stock_data


def _make_raw(dates, closes, ticker="AAPL"):
    return pd.DataFrame({
        "ticker": ticker,
        "trade_date": dates,
        "open": closes,
        "high": [c + 1 for c in closes],
        "low": [c - 1 for c in closes],
        "close": closes,
        "volume": 1000,
        "ingested_at": "2026-11-30T00:00:00",
    })


def _all_dates(n):
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-01-01", periods=n)]


def _fetch(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        return pd.read_sql(
            "SELECT ticker, trade_date, close, daily_return, sma_20 "
            "FROM clean_prices ORDER BY ticker, trade_date",
            conn,
        )


def _run_with(monkeypatch, db_path, raw_df):
    monkeypatch.setattr(main, "extract_stock_data", lambda tickers, period, **_: raw_df.copy())
    main.run_pipeline(["AAPL"], db_path=db_path)


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_rerun_over_overlap_keeps_indicators(workdir, monkeypatch):
    db_path = str(workdir / "etl.db")
    dates = _all_dates(40)
    closes = [100.0 + i + (i % 3) * 0.5 for i in range(40)]

    # Run 1: days 0-29. Run 2: days 25-39 (overlaps 25-29).
    _run_with(monkeypatch, db_path, _make_raw(dates[:30], closes[:30]))
    _run_with(monkeypatch, db_path, _make_raw(dates[25:], closes[25:]))

    # What the table should hold: indicators computed over the full history.
    expected, _ = transform_stock_data(_make_raw(dates, closes))
    actual = _fetch(db_path)

    assert len(actual) == 40
    # The overlap's first day had its daily_return erased before the fix.
    first_overlap = actual[actual["trade_date"] == dates[25]].iloc[0]
    assert first_overlap["daily_return"] == pytest.approx(closes[25] / closes[24] - 1)
    pd.testing.assert_series_equal(
        actual["daily_return"], expected["daily_return"], check_names=False
    )
    pd.testing.assert_series_equal(
        actual["sma_20"], expected["sma_20"], check_names=False
    )


def test_batch_after_stored_history_uses_it(workdir, monkeypatch):
    """A batch with no overlap still needs the stored days before it."""
    db_path = str(workdir / "etl.db")
    dates = _all_dates(30)
    closes = [50.0 + i * 0.7 for i in range(30)]

    _run_with(monkeypatch, db_path, _make_raw(dates[:25], closes[:25]))
    _run_with(monkeypatch, db_path, _make_raw(dates[25:], closes[25:]))

    expected, _ = transform_stock_data(_make_raw(dates, closes))
    actual = _fetch(db_path)

    pd.testing.assert_series_equal(
        actual["daily_return"], expected["daily_return"], check_names=False
    )
    pd.testing.assert_series_equal(
        actual["sma_20"], expected["sma_20"], check_names=False
    )


def test_history_does_not_leak_across_tickers(workdir, monkeypatch):
    db_path = str(workdir / "etl.db")
    dates = _all_dates(3)

    _run_with(monkeypatch, db_path, _make_raw(dates[:2], [10.0, 11.0], ticker="AAA"))
    # A different ticker's first row must stay NULL: it has no history of its own.
    _run_with(monkeypatch, db_path, _make_raw(dates[2:], [500.0], ticker="BBB"))

    actual = _fetch(db_path)
    bbb = actual[actual["ticker"] == "BBB"].iloc[0]
    assert pd.isna(bbb["daily_return"])
