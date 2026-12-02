import sqlite3
from contextlib import closing

import pandas as pd
import pytest

import main


def test_run_fails_when_no_ticker_returns_data(tmp_path, monkeypatch) :
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main , "extract_stock_data",
lambda tickers , period="1mo", **_ : pd.DataFrame())
    db_path = str(tmp_path/"test.db")

    with pytest.raises(ValueError,match="No data extracted") :
        main.run_pipeline(["AAA","BBB"],db_path =  db_path)

    with closing(sqlite3.connect(db_path)) as conn :
        status , error_message = conn.execute(
            """
                SELECT status,error_message FROM etl_run_logs
        """
        ).fetchone()
    assert status == "FAILED"
    assert "No data extracted" in error_message

