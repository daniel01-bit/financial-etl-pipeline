import logging
import os

import pandas as pd

logger = logging.getLogger(__name__)


SMA_WINDOW = 20


def _add_indicators(clean_df: pd.DataFrame, history_df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add daily_return and sma_20, using stored history for context.

    history_df holds earlier rows already in clean_prices (ticker, trade_date,
    close). Without it the first row of every batch has no previous day and
    the first 19 rows have no full SMA window, so a rerun over overlapping
    dates would replace correct stored values with NULL.
    History rows are only used for the calculation and are dropped after.
    """
    df = clean_df.copy()
    df["_is_history"] = False

    if history_df is not None and not history_df.empty:
        hist = history_df[["ticker", "trade_date", "close"]].copy()
        hist = hist[hist["ticker"].isin(df["ticker"].unique())]
        # The batch wins for any date it already contains.
        batch_keys = set(zip(df["ticker"], df["trade_date"]))
        hist = hist[[k not in batch_keys for k in zip(hist["ticker"], hist["trade_date"])]]
        hist["_is_history"] = True
        df = pd.concat([df, hist], ignore_index=True)

    df = df.sort_values(["ticker", "trade_date"]).reset_index(drop=True)
    df["daily_return"] = df.groupby("ticker")["close"].pct_change()
    df["sma_20"] = df.groupby("ticker")["close"].transform(
        lambda s: s.rolling(window=SMA_WINDOW).mean()
    )

    df = df[~df["_is_history"]].drop(columns="_is_history")
    return df.reset_index(drop=True)


REQUIRED_COLS = ["ticker", "trade_date", "open", "high", "low", "close", "volume"]
PRICE_COLS = ["open", "high", "low", "close"]


def _hard_rules(df: pd.DataFrame) -> dict[str,pd.Series]:
    """Per-row rules that make a row unusable. True = the rule is violated."""
    return {
        "null_value": df[REQUIRED_COLS].isna().any(axis=1),
        "non_positive_price": (df[PRICE_COLS] <= 0).any(axis=1),
        "high_lt_low": df["high"] < df["low"],
        "ohlc_inconsistent": (df["high"] < df[["open", "close"]].max(axis=1))
        | (df["low"] > df[["open", "close"]].min(axis=1)),
        "negative_volume": df["volume"] < 0,
    }


def transform_stock_data(raw_df: pd.DataFrame, history_df: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    if raw_df.empty:
        logger.warning("Input DataFrame is empty. Skipping transform.")
        return pd.DataFrame(), pd.DataFrame()
    missing = [c for c in REQUIRED_COLS if c not in raw_df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    df = raw_df.copy().reset_index(drop=True)

    rules = _hard_rules(df)
    hard_mask = pd.DataFrame(rules).any(axis=1)

    # Duplicates are judged among rows that passed the hard rules, so an invalid
    # first row cannot cause a later valid row for the same key to be rejected.
    survivors = df[~hard_mask]
    dup_flags = survivors.duplicated(subset=["ticker", "trade_date"], keep="first")
    dup_mask = pd.Series(False, index=df.index)
    dup_mask.loc[survivors.index[dup_flags.to_numpy()]] = True
    rules["duplicate_key"] = dup_mask

    reasons = pd.DataFrame(rules)
    invalid_mask = reasons.any(axis=1)

    rejected_df = df[invalid_mask].copy()
    rejected_df["reject_reason"] = [
        ";".join(name for name, hit in row.items() if hit)
        for _, row in reasons[invalid_mask].iterrows()
    ]
    clean_df = df[~invalid_mask].copy()

    if not rejected_df.empty:
        os.makedirs("data", exist_ok=True)
        rejected_df.to_csv("data/rejected_rows.csv", index=False)

    clean_df = clean_df.sort_values(["ticker", "trade_date"]).reset_index(drop=True)

    clean_df = _add_indicators(clean_df, history_df)
    logger.info(f"Transform complete : {len(clean_df)} clean rows, {len(rejected_df)} rejected rows")

    return clean_df, rejected_df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    sample_df = pd.DataFrame([
        # แถวดี 2 แถว (จะได้เช็ก daily_return ด้วย)
        {"ticker": "AAPL", "trade_date": "2026-11-01", "open": 100.0, "high": 105.0, "low": 99.0, "close": 100.0, "volume": 1000},
        {"ticker": "AAPL", "trade_date": "2026-11-02", "open": 101.0, "high": 110.0, "low": 100.0, "close": 105.0, "volume": 1200},
        # แถวเสีย 1: มีค่าว่าง (None/NaN)
        {"ticker": "AAPL", "trade_date": "2026-11-03", "open": None,  "high": 110.0, "low": 100.0, "close": 105.0, "volume": 1200},
        # แถวเสีย 2: ราคาปิดติดลบ (close <= 0)
        {"ticker": "AAPL", "trade_date": "2026-11-04", "open": 100.0, "high": 105.0, "low": 95.0,  "close": -10.0, "volume": 1200},
        # แถวเสีย 3: หุ้นและวันที่ซ้ำกับแถวแรก
        {"ticker": "AAPL", "trade_date": "2026-11-01", "open": 100.0, "high": 105.0, "low": 99.0,  "close": 100.0, "volume": 1000},
        # แถวเสีย 4: High ต่ำกว่า Low
        {"ticker": "AAPL", "trade_date": "2026-11-05", "open": 100.0, "high": 90.0,  "low": 105.0, "close": 100.0, "volume": 1200},
    ])

    clean, rejected = transform_stock_data(sample_df)
    print("\n--- CLEAN ---")
    print(clean[["ticker", "trade_date", "close", "daily_return", "sma_20"]])
    print("\n--- REJECTED ---")
    print(rejected[["ticker", "trade_date", "open", "high", "low", "close"]])  