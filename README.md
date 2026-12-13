# financial-etl-pipeline

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://financial-etl-pipeline.streamlit.app/)

**Language:** **English** | [ภาษาไทย](README.th.md)

A small, honest ETL pipeline built to learn data engineering: it fetches daily stock prices from `yfinance`, quarantines bad rows, computes `daily_return` and `sma_20`, and loads everything into SQLite so that reruns never create duplicates. Every run is logged.

**It runs by itself every weekday** on GitHub Actions and keeps its database on the `data` branch. It is a data project, not a trading strategy: nothing here predicts prices.

---

## Current Status (read first)

| Area | Status |
| :--- | :--- |
| Stage | Working end to end. Scheduled daily run on GitHub Actions passed 3 of 3 checks (3–5 Dec 2026) |
| Data so far | 650 clean rows for 6 tickers (`NVDA AAPL GOOGL ANT SPCX BBL.BK`), 2 Jun – 4 Dec 2026, on the `data` branch |
| Data quality | Every run is written to `etl_run_logs` with rows extracted / loaded / rejected and `SUCCESS` or `FAILED`. Bad rows go to `data/rejected_rows.csv` with a reason |
| Tests | 31 `pytest` tests, all pass, no internet needed. CI runs `ruff` + `pytest` on Ubuntu, Python 3.12 |
| Size | ~900 lines of Python (`main.py`, `app.py`, `src/`) + ~570 lines of tests |
| Authorship | Written by the repo owner as a learning project, with AI (Claude) guiding and reviewing; some parts were written with Claude's help (see Development Notes) |
| Live demo | Streamlit Community Cloud (badge above). No API key needed |

---

## How It Works

```mermaid
flowchart LR
    YF(["yfinance"]) --> E["extract<br/>OHLCV per ticker, retry + backoff"]
    E --> T["transform<br/>6 reject rules, daily_return, sma_20"]
    T -->|bad rows + reason| R["data/rejected_rows.csv"]
    T --> L["load<br/>upsert, one transaction"]
    L --> DB[("SQLite<br/>raw_prices · clean_prices · etl_run_logs")]
    DB --> APP["Streamlit dashboard"]
    DB --> SQL["sql/analytics.sql"]
    GH["GitHub Actions<br/>weekdays 23:17 UTC"] -.-> E
    DB -.->|commit on success| DATA["branch: data"]
```

| Step | File | What it does |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | Fetches OHLCV one ticker at a time with `auto_adjust=False`. Dates become `YYYY-MM-DD` in the market's local time (no UTC shift). Up to 3 tries per ticker; a ticker that still fails is skipped and logged, not the whole run |
| Transform | `src/transform.py` | Quarantines 6 kinds of bad rows (`null_value`, `non_positive_price`, `high_lt_low`, `ohlc_inconsistent`, `negative_volume`, `duplicate_key`), then computes `daily_return` and `sma_20` per ticker using the history already in `clean_prices` |
| Load | `src/load.py` | `raw_prices` (append-only), `clean_prices` (`PRIMARY KEY (ticker, trade_date)`, upsert, `CHECK (close > 0 AND high >= low)`, never overwrites an indicator with `NULL`), `etl_run_logs` |
| Orchestrator | `main.py` | Runs extract → transform → load; data and run log are written in one transaction. A run that crashes or gets no data at all is logged as `FAILED` and raises |
| Report | `src/report.py` | Read-only helpers for the dashboard |
| Dashboard | `app.py` | Streamlit, burgundy theme with a dark-mode toggle: shows the scheduled run's database from the `data` branch (read-only, refreshed hourly, with its last update time), stock picker, a run button that writes to a separate trial database, latest run, charts, latest prices, run history, rejected rows |

---

## Scheduled Run (GitHub Actions)

`.github/workflows/etl.yml` runs **Monday to Friday at 23:17 UTC (Tuesday to Saturday 06:17 Bangkok time)** with `--period 5d` on `NVDA AAPL GOOGL ANT SPCX BBL.BK`.

1. Restore the database from the `data` branch
2. Run `main.py`
3. Force-push the database to `data` as a single snapshot commit, only when the run succeeded and something changed
4. Write a summary of the last `etl_run_logs` row and keep `logs/etl.log` + the database as a 7-day artifact

You can also start it by hand: **Actions → Scheduled ETL → Run workflow**, with your own tickers and period. In practice GitHub starts scheduled runs late (5–23 hours late in the first week); the data still arrives, just later.

### Why the database lives on a `data` branch

- It is free and needs no upkeep, which fits a small showcase pipeline (~6 tickers, a database of a few hundred KB).
- Each run replaces the branch with one orphan commit holding only `financial_etl.db` (force-pushed with `--force-with-lease`), so git history does not grow with a new binary copy every day. The database itself already keeps all historical rows.
- The 7-day Actions artifact (`etl-log-<run_id>`) is the rolling backup if a bad run is pushed.
- Only one writer runs at a time, through the workflow's `concurrency: scheduled-etl` group.
- Limits: there is no point-in-time history beyond 7 days, and a git branch is not a database server. With more than one writer or service, or once the database reaches tens of MB, move to a hosted SQLite-compatible database such as Turso.

---

## Quick Start

Tested with Python 3.12.

```powershell
python -m pip install -r requirements.txt

python main.py                                   # default: AAPL MSFT BBL.BK INVALID123, 1 month
python main.py --tickers AAPL TSLA --period 5d   # pick tickers and period
python -m streamlit run app.py                   # dashboard at http://localhost:8501
```

`--period` takes `yfinance` values such as `5d`, `1mo`, `6mo`, `1y`. `INVALID123` in the default list is there on purpose, to show that a broken ticker is skipped. The dashboard downloads `financial_etl.db` from the `data` branch and caches it for 1 hour. Its fetch button writes only to a trial database (`data/trial_etl.db`, labelled as trial data). If the download fails, it shows a warning and falls back to fetching AAPL, MSFT and BBL.BK for 3 months into the trial database. You can pick up to 8 tickers. Environment variables: `ETL_DATA_DB_URL`, `ETL_SCHEDULED_DB_PATH`, `ETL_TRIAL_DB_PATH`.

Output files: `data/financial_etl.db`, `data/rejected_rows.csv` (only written when there are bad rows), `logs/etl.log`.

### Analysis queries

`sql/analytics.sql` has 6 queries:

| # | Query | SQL used |
| :---: | :--- | :--- |
| 1 | Latest price per ticker | correlated subquery |
| 2 | Average close and volume per ticker | `GROUP BY` |
| 3 | Top 3 daily returns per ticker | `ROW_NUMBER()` |
| 4 | Last 10 ETL runs | `ORDER BY ... LIMIT` |
| 5 | Max drawdown and current drawdown | running `MAX() OVER (... ROWS BETWEEN ...)`, self-join |
| 6 | Daily data-quality summary (Bangkok dates) | `date(..., '+7 hours')`, `NULLIF` |

Run the whole file:

```powershell
python -c "import sqlite3,pandas as pd; c=sqlite3.connect('data/financial_etl.db'); [print(pd.read_sql(s,c),'\n') for s in open('sql/analytics.sql',encoding='utf-8').read().split(';') if s.strip()]"
```

---

## Tests and CI

```powershell
python -m pytest -q          # 31 tests, no internet needed
python -m ruff check .       # lint (rules E4, E7, E9, F, I in ruff.toml)
```

`.github/workflows/ci.yml` runs both on every push to `main` and every pull request. The tests cover the reject rules, `daily_return` per ticker, upsert and reruns, the CHECK constraint, the run log, indicators surviving an overlapping rerun, `FAILED` on no data, skipped tickers, local-time dates, retry/backoff, unadjusted prices, the CLI, `src/report.py` and the Streamlit app (with `AppTest` on a temporary database).

---

## Limitations

- **Prices are stored as `REAL` (float).** Fine for price analysis, not for account balances.
- **Prices are not adjusted for dividends** (`auto_adjust=False`), so stored data never changes after a dividend. On an ex-dividend day `daily_return` drops by about the dividend (price return, not total return).
- **`sma_20` is `NULL` for the first 19 days** of each ticker; later runs continue from the stored history.
- If a range of dates is missing between stored data and a new batch, the first `daily_return` compares with the last close available.
- `raw_prices` is append-only, so reruns add duplicate raw rows (kept on purpose as raw history).
- `data/rejected_rows.csv` is overwritten when a run has bad rows and is not cleared when the next run has none.
- If `init_db` itself fails (for example the database file cannot be opened), no `FAILED` row is written.
- On Streamlit Community Cloud the trial database is not persistent, and anyone who opens the app can press the fetch button (it never changes the scheduled data).
- GitHub disables scheduled workflows on a public repo after 60 days without activity; re-enable it in the Actions tab.

## Layout

```
main.py              orchestrator + CLI (--tickers, --period)
app.py               Streamlit dashboard
src/
  extract.py         yfinance fetch, retry + backoff
  transform.py       reject rules, daily_return, sma_20
  load.py            SQLite schema, upsert, run log
  report.py          read-only queries for the dashboard
sql/analytics.sql    6 analysis queries
tests/               31 pytest tests
.github/workflows/   ci.yml (lint + tests), etl.yml (scheduled run)
run_etl.bat          run main.py from .venv on Windows (for Task Scheduler)
```

## Next Steps

1. Alert on failure: test that a run where every ticker fails turns red in Actions and sends an email
2. Move default settings into a config file / `.env`

## Development Notes

The repo owner wrote this project with AI guiding and reviewing. Parts written with Claude's help: computing indicators from stored history (`history_df` / `_add_indicators`), marking no-data runs as `FAILED`, the CI workflow, the Streamlit dashboard (`app.py`, `src/report.py`) and its tests.
