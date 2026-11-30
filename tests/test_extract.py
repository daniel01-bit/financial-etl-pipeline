import pandas as pd

from src.extract import to_trade_date


def test_bangkok_midnight_keeps_local_date():
    s = pd.Series(pd.to_datetime(["2026-11-03"]).tz_localize("Asia/Bangkok"))
    assert to_trade_date(s).tolist() == ["2026-11-03"]
    