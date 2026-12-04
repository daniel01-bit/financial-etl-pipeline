# financial-etl-pipeline

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://financial-etl-pipeline.streamlit.app/)

[🇹🇭 ภาษาไทย](README.md) | 🇬🇧 English

**Try the dashboard online:** https://financial-etl-pipeline.streamlit.app/

A small ETL pipeline (Python + Pandas + SQLite): fetch daily stock prices from `yfinance` → validate and quarantine bad rows → compute `daily_return` and `sma_20` → load into SQLite so reruns never create duplicates, with a log entry for every run.

```text
yfinance ──► extract ──► transform ──► load ──► data/financial_etl.db
                             │                    ├─ raw_prices      (raw, append-only)
                             │                    ├─ clean_prices    (clean rows + indicators)
                             ▼                    └─ etl_run_logs    (one row per run)
                  data/rejected_rows.csv
                  (bad rows + reason)
```

---

## Current status

The pipeline works end to end, with 31 tests and CI (`pytest` + `ruff`). An internet connection is only needed when running the real pipeline; the tests run offline.

| Stage | File | What it does |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | Fetches OHLCV per ticker and formats the date as `YYYY-MM-DD` in the exchange's local time (no UTC conversion, so dates do not shift by a day). A ticker that fails is skipped and logged; it does not fail the whole run. |
| Transform | `src/transform.py` | Moves bad rows to `data/rejected_rows.csv` with a `reject_reason` column. Six reasons: `null_value`, `non_positive_price`, `high_lt_low`, `ohlc_inconsistent`, `negative_volume`, `duplicate_key`. Then computes `daily_return` and `sma_20` (20-day) per ticker, using history already stored in `clean_prices` as context. |
| Load | `src/load.py` | Three tables: `raw_prices` (raw, append-only), `clean_prices` (`PRIMARY KEY (ticker, trade_date)`, upsert via `ON CONFLICT DO UPDATE`, `CHECK (close > 0 AND high >= low)`, never overwrites existing indicator values with `NULL`), and `etl_run_logs`. |
| Orchestrator | `main.py` | Runs Extract → Transform → Load. Loading and the run log happen in one transaction. If the run errors, or no ticker returns any data, it records `FAILED` with the error message and re-raises. Accepts `--tickers` and `--period`. |
| Report | `src/report.py` | Read-only helpers for the app: read `clean_prices`/`etl_run_logs`, latest row per ticker, close indexed to 100, 7-day price move. |
| Dashboard | `app.py` | Streamlit app in a burgundy theme with a dark-mode switch: stock picker (choose or type a symbol, pick by group, 7-day movers), a button that runs the pipeline, last-run summary, chart, latest prices, run history and rejected rows. |

---

## Usage

Tested with Python 3.12 in CI.

```powershell
python -m pip install -r requirements.txt

python main.py                                          # defaults: AAPL MSFT BBL.BK INVALID123, 1 month
python main.py --tickers AAPL TSLA --period 5d          # choose tickers and period
python main.py --help
```

Example analysis queries are in `sql/analytics.sql`. There are 6: (1) latest price per ticker, (2) average close and volume, (3) top 3 daily returns, (4) the last 10 ETL runs, (5) max drawdown and current drawdown, (6) a daily data-quality summary from `etl_run_logs` (dates in Bangkok time). Run the whole file with:

```powershell
python -c "import sqlite3,pandas as pd; c=sqlite3.connect('data/financial_etl.db'); [print(pd.read_sql(s,c),'\n') for s in open('sql/analytics.sql',encoding='utf-8').read().split(';') if s.strip()]"
```

`--period` takes `yfinance` values such as `5d`, `1mo`, `6mo`, `1y`. (`INVALID123` in the defaults is intentionally unfetchable, to demonstrate skipping a failing ticker.)

### Dashboard (Streamlit)

```powershell
python -m streamlit run app.py
```

Open http://localhost:8501. If the database is empty, the app loads AAPL, MSFT and BBL.BK for 3 months once. Pick up to 8 stocks and press the fetch button to run the pipeline for them. Set `ETL_DB_PATH` to use another database file.

The app is deployed at https://financial-etl-pipeline.streamlit.app/ (Streamlit Community Cloud, from the `main` branch).

**Deploy on Streamlit Community Cloud:** at share.streamlit.io choose Create app → repo `daniel01-bit/financial-etl-pipeline`, branch `main`, file `app.py` (Advanced settings: Python 3.12) → Deploy. The cloud machine has no permanent disk, so the database starts over whenever the app restarts.

Output files: `data/financial_etl.db`, `data/rejected_rows.csv` (written only on runs that have rejected rows, and overwritten each time), `logs/etl.log`.

### Example queries

```sql
SELECT ticker, trade_date, close, daily_return
FROM clean_prices
ORDER BY ticker, trade_date DESC
LIMIT 10;

SELECT run_id, status, rows_extracted, rows_loaded, rows_rejected, error_message
FROM etl_run_logs
ORDER BY run_id DESC;
```

---

## Tests, CI and lint

```powershell
python -m pytest -q          # 29 tests, no network needed
python -m ruff check .       # lint (rules E4, E7, E9, F, I in ruff.toml)
```

GitHub Actions (`.github/workflows/ci.yml`) runs `ruff check .` and `pytest -q` on every push to `main` and every pull request. The tests cover: reject rules, `daily_return` not crossing tickers, upsert and reruns, the CHECK constraint, the run log, rerunning over overlapping dates without losing indicators, a run with no data being `FAILED`, a raising ticker being skipped, local-time dates, retry/backoff, the CLI, the helpers in `src/report.py`, and the Streamlit page (with `AppTest` on a temporary database).

---

## Known limitations

- **Prices are stored as `REAL` (float).** Fine for analysing stock prices, not suitable for ledger or account balances.
- **On the first run, `sma_20` is `NULL` for the first 19 days of each ticker** (not enough history yet). Later runs use history from `clean_prices`.
- **Prices are the real traded prices, not dividend-adjusted** (`auto_adjust=False`), so stored rows do not change after each dividend. As a result `daily_return` on an ex-dividend day drops by about the dividend (it is a price return, not a total return).
- If there is a gap in dates between stored data and a new batch, the first `daily_return` of the batch is computed against the latest stored close.
- `raw_prices` is append-only, so repeated runs add duplicate raw rows (intentional raw history).
- `data/rejected_rows.csv` is overwritten whenever there are rejected rows, and is not removed when a later run has none.
- If `init_db` itself fails (for example the database file cannot be opened), no `FAILED` entry is written to `etl_run_logs`.
- Fetching retries up to 3 times (waits 1s, 2s); if it still fails the ticker is skipped and logged for that run.
- On Streamlit Community Cloud the database is not permanent (it is lost when the app restarts), and anyone who opens the app can press the fetch button.
- GitHub Actions (`.github/workflows/etl.yml`) runs the pipeline every Tuesday to Saturday at 06:17 Bangkok time (23:17 UTC Monday to Friday) for `NVDA AAPL GOOGL ANT SPCX BBL.BK`, and keeps the database on the `data` branch (committed only after a successful run). You can also start it from the Actions tab with Run workflow.
- GitHub disables scheduled workflows in a public repository after 60 days with no activity. If that happens, re-enable it in the Actions tab.

---

## Next steps

1. Add more queries to `sql/analytics.sql` (for example cumulative return)
2. Move defaults to a config file / `.env`

---

## Development notes

This project is developed by the repository owner, with AI help for guidance and review. Some parts were written with Claude's help: computing indicators from stored history (`history_df` / `_add_indicators`), making a run with no data `FAILED`, the CI workflow, and the Streamlit dashboard (`app.py`, `src/report.py`) with its tests.
