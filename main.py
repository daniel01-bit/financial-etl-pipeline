import argparse
import logging
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing

from src.extract import extract_stock_data
from src.load import (
    DEFAULT_DB_PATH,
    fetch_price_history,
    init_db,
    load_clean_prices,
    load_raw_prices,
    log_etl_run,
)
from src.transform import transform_stock_data

logger = logging.getLogger(__name__)


def setup_logging(log_path: str="logs/etl.log") -> None:
    log_dir = os.path.dirname(log_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s ",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
        force=True,
    )


def run_pipeline(
    tickers: list[str],
    period: str = "1mo",
    db_path: str = DEFAULT_DB_PATH,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> None:
    init_db(db_path)

    rows_extracted = 0
    rows_loaded = 0
    rows_rejected = 0

    try:
        logger.info(f"Starting ETL pipeline for {tickers} (period={period})")

        raw_df = extract_stock_data(tickers, period=period, on_progress=on_progress)
        rows_extracted = len(raw_df)

        if raw_df.empty:
            raise ValueError(f"No data extracted for any ticker: {tickers}")

        
        with closing(sqlite3.connect(db_path)) as conn:
            history_df = fetch_price_history(raw_df, conn)

        clean_df, rejected_df = transform_stock_data(raw_df, history_df=history_df)
        rows_rejected = len(rejected_df)

        with closing(sqlite3.connect(db_path)) as conn:
            with conn:
                load_raw_prices(raw_df, conn)
                rows_loaded = load_clean_prices(clean_df, conn)
                log_etl_run(
                    conn, rows_extracted, rows_loaded, rows_rejected, status="SUCCESS"
                )
        logger.info(
            f"ETL pipeline finished: extracted={rows_extracted},"
            f"loaded= {rows_loaded}, rejected= {rows_rejected}"
        )
    except Exception as e:
        logger.exception("ETL pipeline failed")

        with closing(sqlite3.connect(db_path)) as conn:
            with conn:
                log_etl_run(
                    conn,
                    rows_extracted,
                    rows_loaded,
                    rows_rejected,
                    status="FAILED",
                    error_message=str(e),
                )
            raise

DEFAULT_TICKERS = ["AAPL", "MSFT", "BBL.BK", "INVALID123"]

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Financial ETL pipeline")
    parser.add_argument(
        "--tickers", nargs="+", default=DEFAULT_TICKERS,
        help="ticker symbols, e.g. --tickers AAPL MSFT BBL.BK",
    )
    parser.add_argument(
        "--period", default="1mo",
        help="yfinance period such as 5d, 1mo, 6mo, 1y (default: 1mo)",
    )
    return parser.parse_args(argv)

if __name__ == "__main__":
    args = parse_args()
    setup_logging()
    run_pipeline(tickers=args.tickers, period=args.period)
