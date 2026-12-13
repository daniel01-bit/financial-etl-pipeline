"""Rows for a session that has not closed yet are dropped, not rejected."""
from datetime import datetime, timezone

import pandas as pd

from src.transform import market_for, transform_stock_data


def _row(ticker, trade_date, close=100.0):
    return {
        "ticker": ticker,
        "trade_date": trade_date,
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "volume": 1000,
    }


def _raw(ticker, today="2026-12-11"):
    return pd.DataFrame([
        _row(ticker, "2026-12-10"),
        _row(ticker, today, close=101.0),
    ])


def _utc(hour, minute=0):
    return datetime(2026, 12, 11, hour, minute, tzinfo=timezone.utc)


def test_market_for_uses_suffix():
    assert market_for("BBL.BK")[0] == "Asia/Bangkok"
    assert market_for("bbl.bk")[0] == "Asia/Bangkok"
    assert market_for("AAPL")[0] == "America/New_York"


def test_bk_before_close_drops_today(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 07:44 UTC = 14:44 Bangkok, SET still open.
    clean, rejected = transform_stock_data(_raw("BBL.BK"), now=_utc(7, 44))

    assert clean["trade_date"].tolist() == ["2026-12-10"]
    assert rejected.empty
    assert not (tmp_path / "data" / "rejected_rows.csv").exists()


def test_bk_after_close_keeps_today(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 12:22 UTC = 19:22 Bangkok, SET closed.
    clean, rejected = transform_stock_data(_raw("BBL.BK"), now=_utc(12, 22))

    assert clean["trade_date"].tolist() == ["2026-12-10", "2026-12-11"]
    assert rejected.empty


def test_us_before_close_drops_today(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 20:00 UTC = 15:00 New York (EST), market open.
    clean, _ = transform_stock_data(_raw("AAPL"), now=_utc(20))

    assert clean["trade_date"].tolist() == ["2026-12-10"]


def test_us_after_close_keeps_today(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 23:00 UTC = 18:00 New York, market closed.
    clean, _ = transform_stock_data(_raw("AAPL"), now=_utc(23))

    assert clean["trade_date"].tolist() == ["2026-12-10", "2026-12-11"]


def test_each_ticker_uses_its_own_market(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw = pd.concat([_raw("BBL.BK"), _raw("AAPL")], ignore_index=True)
    # 12:22 UTC: Bangkok closed (19:22), New York not open yet (07:22) but
    # the New York date is already 2026-12-11, so AAPL's 12-11 bar is dropped.
    clean, _ = transform_stock_data(raw, now=_utc(12, 22))

    kept = set(zip(clean["ticker"], clean["trade_date"]))
    assert kept == {
        ("AAPL", "2026-12-10"),
        ("BBL.BK", "2026-12-10"),
        ("BBL.BK", "2026-12-11"),
    }


def test_us_previous_day_kept_before_local_midnight(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 03:00 UTC on 12-11 = 22:00 New York on 12-10: the 12-10 session closed.
    clean, _ = transform_stock_data(
        _raw("AAPL", today="2026-12-11").iloc[:1], now=_utc(3)
    )

    assert clean["trade_date"].tolist() == ["2026-12-10"]


def test_all_rows_unclosed_returns_empty_clean(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw = pd.DataFrame([_row("BBL.BK", "2026-12-11")])
    clean, rejected = transform_stock_data(raw, now=_utc(7, 44))

    assert clean.empty
    assert rejected.empty
