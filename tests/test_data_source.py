"""Tests for src/data_source.py. The network is replaced by a fake urlopen."""

import io
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from urllib.error import URLError

import pytest

from src.data_source import download_db, format_bangkok, last_success_time
from src.load import init_db, log_etl_run


@pytest.fixture
def good_db(tmp_path):
    db = str(tmp_path / "remote.db")
    init_db(db)
    with closing(sqlite3.connect(db)) as conn:
        with conn:
            log_etl_run(conn, 5, 5, 0, status="SUCCESS")
    with open(db, "rb") as f:
        return f.read()


def _serve(monkeypatch, payload=b"", error=None):
    def fake_urlopen(url, timeout=None):
        if error:
            raise error
        return io.BytesIO(payload)

    monkeypatch.setattr("src.data_source.urlopen", fake_urlopen)


def test_download_writes_checked_db(tmp_path, monkeypatch, good_db):
    _serve(monkeypatch, payload=good_db)
    dest = str(tmp_path / "sub" / "scheduled.db")
    assert download_db("https://example.invalid/x.db", dest) == dest
    with closing(sqlite3.connect(dest)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM etl_run_logs").fetchone()[0] == 1
    assert not (tmp_path / "sub" / "scheduled.db.tmp").exists()


@pytest.mark.parametrize("payload", [b"<html>404</html>", None])
def test_bad_download_keeps_previous_copy(tmp_path, monkeypatch, good_db, payload):
    dest = str(tmp_path / "scheduled.db")
    with open(dest, "wb") as f:
        f.write(good_db)
    if payload is None:  # a valid SQLite file without the ETL tables
        other = str(tmp_path / "empty.db")
        with closing(sqlite3.connect(other)) as conn:
            conn.execute("CREATE TABLE t (x)")
        with open(other, "rb") as f:
            payload = f.read()
    _serve(monkeypatch, payload=payload)
    with pytest.raises(ValueError):
        download_db("https://example.invalid/x.db", dest)
    with open(dest, "rb") as f:
        assert f.read() == good_db
    assert not (tmp_path / "scheduled.db.tmp").exists()


def test_network_error_is_raised(tmp_path, monkeypatch):
    _serve(monkeypatch, error=URLError("down"))
    with pytest.raises(URLError):
        download_db("https://example.invalid/x.db", str(tmp_path / "scheduled.db"))
    assert not (tmp_path / "scheduled.db").exists()


def test_last_success_time_skips_failed_runs(tmp_path):
    db = str(tmp_path / "runs.db")
    init_db(db)
    assert last_success_time(db) is None
    with closing(sqlite3.connect(db)) as conn:
        with conn:
            log_etl_run(conn, 5, 5, 0, status="SUCCESS")
            log_etl_run(conn, 0, 0, 0, status="FAILED", error_message="x")
            conn.execute("UPDATE etl_run_logs SET run_timestamp = '2026-12-12T12:22:30.9+00:00' WHERE run_id = 1")
    assert last_success_time(db) == datetime(2026, 12, 12, 12, 22, 30, 900000, tzinfo=timezone.utc)


def test_format_bangkok_adds_seven_hours():
    ts = datetime(2026, 12, 12, 20, 5, tzinfo=timezone.utc)
    assert format_bangkok(ts) == "2026-12-13 03:05 (เวลาไทย)"
