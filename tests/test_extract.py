import pandas as pd

from src.extract import extract_stock_data, to_trade_date


def test_bangkok_midnight_keeps_local_date():
    s = pd.Series(pd.to_datetime(["2026-11-03"]).tz_localize("Asia/Bangkok"))
    assert to_trade_date(s).tolist() == ["2026-11-03"]


class _FakeTicker :
    def __init__(self,symbol):
        self.symbol = symbol

    def history(self, period="1mo", **kwargs):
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
    monkeypatch.setattr("src.extract.time.sleep", lambda s: None)
    df =  extract_stock_data(["GOOD","BAD"])

    assert set(df["ticker"]) == {"GOOD"}
    assert len(df) == 2


class _FlakyTicker(_FakeTicker):
    calls = 0

    def history(self, period="1mo", **kwargs):
        type(self).calls += 1
        if type(self).calls <= 2:
            raise RuntimeError("temporary")
        return super().history(period)


def test_extract_retries_then_succeeds(monkeypatch):
    _FlakyTicker.calls = 0
    sleeps = []
    monkeypatch.setattr("src.extract.yf.Ticker", _FlakyTicker)
    monkeypatch.setattr("src.extract.time.sleep", sleeps.append)

    df = extract_stock_data(["GOOD"])

    assert _FlakyTicker.calls == 3
    assert sleeps == [1.0, 2.0]
    assert len(df) == 2


def test_extract_gives_up_after_max_retries(monkeypatch):
    sleeps = []
    monkeypatch.setattr("src.extract.yf.Ticker", _FakeTicker)
    monkeypatch.setattr("src.extract.time.sleep", sleeps.append)

    df = extract_stock_data(["BAD"])

    assert df.empty
    assert sleeps == [1.0, 2.0] 


def test_extract_reports_progress_for_every_ticker(monkeypatch):
    monkeypatch.setattr("src.extract.yf.Ticker", _FakeTicker)
    monkeypatch.setattr("src.extract.time.sleep", lambda s: None)
    seen = []
    extract_stock_data(["GOOD", "BAD"], on_progress=lambda d, n, t: seen.append((d, n, t)))
    assert seen == [(1, 2, "GOOD"), (2, 2, "BAD")]


class _RecordingTicker(_FakeTicker):
    kwargs_seen = []

    def history(self, period="1mo", **kwargs):
        type(self).kwargs_seen.append(kwargs)
        return super().history(period)


def test_extract_requests_unadjusted_prices(monkeypatch):
    # Dividend-adjusted prices change after every dividend, which would
    # make stored history disagree with new batches (e.g. BBL.BK).
    _RecordingTicker.kwargs_seen = []
    monkeypatch.setattr("src.extract.yf.Ticker", _RecordingTicker)
    extract_stock_data(["GOOD"])
    assert _RecordingTicker.kwargs_seen == [{"auto_adjust": False}]
