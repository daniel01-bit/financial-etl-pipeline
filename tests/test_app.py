"""Smoke tests for the Streamlit app. They use a seeded temporary database and never touch the network."""

import sqlite3
from contextlib import closing

import pandas as pd
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from src.load import init_db, load_clean_prices, log_etl_run  # noqa: E402


@pytest.fixture
def seeded_db(tmp_path, monkeypatch):
    db = str(tmp_path / "app.db")
    init_db(db)
    rows = pd.DataFrame([
        {"ticker": t, "trade_date": f"2026-11-{d:02d}", "open": 100.0, "high": 120.0, "low": 90.0,
         "close": 100.0 + d * k, "volume": 1000, "daily_return": None, "sma_20": None}
        for t, k in [("AAPL", 1.0), ("BBL.BK", -0.5)] for d in range(1, 11)
    ])
    with closing(sqlite3.connect(db)) as conn:
        with conn:
            load_clean_prices(rows, conn)
            log_etl_run(conn, 20, 20, 0, status="SUCCESS")
    monkeypatch.setenv("ETL_DB_PATH", db)
    return db


def _run():
    at = AppTest.from_file("../app.py", default_timeout=30)
    return at.run()


def test_app_renders_stored_data_without_errors(seeded_db):
    at = _run()
    assert not at.exception
    assert at.multiselect(key="pick_sel").value == ["AAPL", "BBL.BK"]
    assert at.metric[0].value == "SUCCESS"
    assert at.metric[3].value == "1"
    assert len(at.dataframe) >= 2


def test_group_button_adds_ticker_to_picker(seeded_db):
    at = _run()
    at.button(key="grp_PTT.BK").click().run()
    assert not at.exception
    assert "PTT.BK" in at.multiselect(key="pick_sel").value


def test_run_button_calls_pipeline_with_picked_tickers(seeded_db, monkeypatch):
    calls = []

    def fake_pipeline(tickers, period, db_path, on_progress=None):
        calls.append((tickers, period))
        for i, t in enumerate(tickers, start=1):
            on_progress(i, len(tickers), t)

    monkeypatch.setattr("main.run_pipeline", fake_pipeline)
    at = _run()
    at.button(key="run_go").click().run()
    assert not at.exception
    assert calls == [(["AAPL", "BBL.BK"], "1mo")]
    assert not at.success  # the green success box is replaced by a progress bar


def test_dark_mode_is_off_by_default_and_switch_adds_dark_styles(seeded_db):
    at = _run()
    assert at.toggle(key="dark_mode").value is False
    assert not any("<style>" in m.value for m in at.markdown)
    at.toggle(key="dark_mode").set_value(True).run()
    assert not at.exception
    assert any("<style>" in m.value for m in at.markdown)
