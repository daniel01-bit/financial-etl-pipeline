import pandas as pd

from src.extract import extract_stock_data, to_trade_date


def test_bangkok_midnight_keeps_local_date():
    s = pd.Series(pd.to_datetime(["2026-11-03"]).tz_localize("Asia/Bangkok"))
    assert to_trade_date(s).tolist() == ["2026-11-03"]


class _FakeTicker :
    def __init__(self,symbol):
        self.symbol = symbol

    def history(self,period="1mo"):
        if self.symbol == "BAD" :
            raise RuntimeError("boom")
        index = pd.DatetimeIndex(["2026-11-03","2026-11-04"], name="Date")
        return pd.DataFrame(
             {"Open": [1.0, 2.0], "High": [2.0, 3.0], "Low": [0.5, 1.5],
             "Close": [1.5, 2.5], "Volume": [100, 200]},
            index=index,
        )

def test_extract_skips_ticker_that_raises(monkeypatch) :
    monkeypatch.setattr("src.extract.yf.Ticker",_FakeTicker)
    df =  extract_stock_data(["GOOD","BAD"])

    assert set(df["ticker"]) == {"GOOD"}
    assert len(df) == 2
