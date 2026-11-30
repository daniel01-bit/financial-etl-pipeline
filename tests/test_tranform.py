import pandas as pd
import pytest 

from src.transform import transform_stock_data


def _make_row(**overrides) :
    """ TEST """
    row ={
        "ticker" : "AAPL",
        "trade_date": "2026-11-01",
        "open":100.0,
        "high":105.0,
        "low": 99.0,
        "close":100.0,
        "volume":1000,
    }
    row.update(overrides)
    return row

def test_rejects_non_positive_close(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(trade_date="2026-11-01",close=100.0),
        _make_row(trade_date="2026-11-02",close=-10.0),
        _make_row(trade_date="2026-11-03",close=0.0),
    ])

    clean,rejected = transform_stock_data(df)

    assert len(clean) ==1 
    assert len(rejected) == 2
    assert (tmp_path / "data" / "rejected_rows.csv").exists()
def test_rejects_null_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(trade_date="2026-11-01", open=100.0),
        _make_row(trade_date="2026-11-02", open=None),
    ])

    clean, rejected = transform_stock_data(df)

    assert len(clean) == 1
    assert len(rejected) == 1


def test_rejects_duplicate_ticker_date(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(ticker="AAPL", trade_date="2026-11-01", close=100.0),
        _make_row(ticker="AAPL", trade_date="2026-11-01", close=102.0),  
    ])

    clean, rejected = transform_stock_data(df)

    assert len(clean) == 1
    assert len(rejected) == 1
    assert clean.iloc[0]["close"] == pytest.approx(100.0)  

def test_rejects_high_less_than_low(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(trade_date="2026-11-01", high=105.0, low=99.0),
        _make_row(trade_date="2026-11-02", high=90.0, low=105.0), 
    ])

    clean, rejected = transform_stock_data(df)

    assert len(clean) == 1
    assert len(rejected) == 1


def test_daily_return_isolated_per_ticker(tmp_path, monkeypatch):
  
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(ticker="AAPL", trade_date="2026-11-01", close=100.0),
        _make_row(ticker="AAPL", trade_date="2026-11-02", close=105.0),
        _make_row(ticker="MSFT", trade_date="2026-11-01", open=400.0, high=405.0, low=399.0, close=400.0),
    ])

    clean, rejected = transform_stock_data(df)

    assert len(rejected) == 0
    aapl_day2 = clean[(clean["ticker"] == "AAPL") & (clean["trade_date"] == "2026-11-02")].iloc[0]
    msft_day1 = clean[(clean["ticker"] == "MSFT") & (clean["trade_date"] == "2026-11-01")].iloc[0]

    assert aapl_day2["daily_return"] == pytest.approx(0.05)
    assert pd.isna(msft_day1["daily_return"]) 


def test_empty_dataframe_returns_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    clean, rejected = transform_stock_data(pd.DataFrame())

    assert clean.empty
    assert rejected.empty


def test_rejects_ohlc_inconsistent_and_negative_volume(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame([
        _make_row(trade_date="2026-11-01"),
        _make_row(trade_date="2026-11-02", high=100.0, close=104.0),
        _make_row(trade_date="2026-11-03", volume=-5),
    ])

    clean, rejected = transform_stock_data(df)

    assert len(clean) == 1
    assert set(rejected["reject_reason"]) == {"ohlc_inconsistent", "negative_volume"}
