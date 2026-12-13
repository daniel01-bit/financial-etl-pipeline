"""Smoke tests for the Streamlit app. They use seeded temporary databases and never touch the network:
the download of the scheduled run's database is replaced by a fake urlopen."""

import io
import sqlite3
from contextlib import closing
from urllib.error import URLError

import pandas as pd
import pytest

pytest.importorskip("streamlit")
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from src.load import init_db, load_clean_prices, log_etl_run  # noqa: E402


def _seed(db: str, tickers: list[tuple[str, float]]) -> str:
    init_db(db)
    rows = pd.DataFrame([
        {"ticker": t, "trade_date": f"2026-11-{d:02d}", "open": 100.0, "high": 120.0, "low": 90.0,
         "close": 100.0 + d * k, "volume": 1000, "daily_return": None, "sma_20": None}
        for t, k in tickers for d in range(1, 11)
    ])
    with closing(sqlite3.connect(db)) as conn:
        with conn:
            load_clean_prices(rows, conn)
            log_etl_run(conn, 20, 20, 0, status="SUCCESS")
            conn.execute("UPDATE etl_run_logs SET run_timestamp = '2026-12-12T12:22:30+00:00'")
    return db


@pytest.fixture
def fake_net(monkeypatch):
    """Record downloads; serve `payload` (bytes) or raise `error`."""
    state = {"calls": [], "payload": b"", "error": None}

    def fake_urlopen(url, timeout=None):
        state["calls"].append(url)
        if state["error"]:
            raise state["error"]
        return io.BytesIO(state["payload"])

    monkeypatch.setattr("src.data_source.urlopen", fake_urlopen)
    return state


@pytest.fixture
def seeded_db(tmp_path, monkeypatch, fake_net):
    """The scheduled run's database (served by the fake network) holds AAPL and BBL.BK."""
    remote = _seed(str(tmp_path / "remote.db"), [("AAPL", 1.0), ("BBL.BK", -0.5)])
    with open(remote, "rb") as f:
        fake_net["payload"] = f.read()
    monkeypatch.setenv("ETL_DATA_DB_URL", "https://example.invalid/financial_etl.db")
    monkeypatch.setenv("ETL_SCHEDULED_DB_PATH", str(tmp_path / "scheduled.db"))
    monkeypatch.setenv("ETL_TRIAL_DB_PATH", str(tmp_path / "trial.db"))
    st.cache_data.clear()
    st.cache_resource.clear()
    yield remote
    st.cache_data.clear()
    st.cache_resource.clear()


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
        calls.append((tickers, period, db_path))
        for i, t in enumerate(tickers, start=1):
            on_progress(i, len(tickers), t)

    monkeypatch.setattr("main.run_pipeline", fake_pipeline)
    at = _run()
    at.button(key="run_go").click().run()
    assert not at.exception
    assert calls == [(["AAPL", "BBL.BK"], "1mo", seeded_db.replace("remote.db", "trial.db"))]
    assert not at.success  # the green success box is replaced by a progress bar


def test_dark_mode_is_off_by_default_and_switch_adds_dark_styles(seeded_db):
    at = _run()
    assert at.toggle(key="dark_mode").value is False
    assert not any("<style>" in m.value for m in at.markdown)
    at.toggle(key="dark_mode").set_value(True).run()
    assert not at.exception
    assert any("<style>" in m.value for m in at.markdown)


def test_app_shows_scheduled_data_read_only_with_last_update_time(seeded_db, fake_net):
    at = _run()
    assert not at.exception
    assert fake_net["calls"] == ["https://example.invalid/financial_etl.db"]
    assert at.segmented_control(key="source").value == "scheduled"
    assert any("ข้อมูลล่าสุด ณ" in m.value and "2026-12-12 19:22 (เวลาไทย)" in m.value for m in at.markdown)
    assert not at.warning  # no trial or fallback label on scheduled data
    with closing(sqlite3.connect(seeded_db.replace("remote.db", "trial.db"))) as conn:
        assert conn.execute("SELECT COUNT(*) FROM clean_prices").fetchone()[0] == 0


def test_download_is_cached_across_reruns(seeded_db, fake_net):
    at = _run()
    at.toggle(key="dark_mode").set_value(True).run()
    _run()  # a new session in the same server process
    assert len(fake_net["calls"]) == 1


def test_run_button_writes_trial_db_and_switches_to_trial_label(seeded_db, monkeypatch):

    def fake_pipeline(tickers, period, db_path, on_progress=None):
        _seed(db_path, [("PTT.BK", 0.2)])

    monkeypatch.setattr("main.run_pipeline", fake_pipeline)
    at = _run()
    at.button(key="run_go").click().run()
    assert not at.exception
    assert at.segmented_control(key="source").value == "trial"
    assert any("ข้อมูลทดลอง" in w.value and "ไม่ใช่ข้อมูลจาก scheduled run" in w.value for w in at.warning)
    with closing(sqlite3.connect(seeded_db)) as conn:  # the scheduled data is untouched
        assert conn.execute("SELECT COUNT(*) FROM clean_prices WHERE ticker = 'PTT.BK'").fetchone()[0] == 0


def test_download_failure_falls_back_to_bootstrap_with_warning(seeded_db, fake_net, monkeypatch):
    fake_net["error"] = URLError("network down")
    calls = []

    def fake_pipeline(tickers, period, db_path, on_progress=None):
        calls.append((tickers, period, db_path))
        _seed(db_path, [("MSFT", 0.3)])

    monkeypatch.setattr("main.run_pipeline", fake_pipeline)
    at = _run()
    assert not at.exception
    assert calls == [(["AAPL", "MSFT", "BBL.BK"], "3mo", seeded_db.replace("remote.db", "trial.db"))]
    assert any("โหลดข้อมูลจาก scheduled ETL" in w.value and "network down" in w.value for w in at.warning)
    assert "source" not in [w.key for w in at.segmented_control]  # no scheduled data to switch to
    assert at.multiselect(key="pick_sel").value == ["MSFT"]
    at.toggle(key="dark_mode").set_value(True).run()
    assert len(fake_net["calls"]) == 1  # the same session does not retry on every rerun
