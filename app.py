"""Streamlit dashboard for financial-etl-pipeline.

Run locally:  python -m streamlit run app.py
The database path can be changed with the ETL_DB_PATH environment variable.
"""

import os
import sqlite3
from contextlib import closing

import altair as alt
import pandas as pd
import streamlit as st

from main import run_pipeline
from src.load import DEFAULT_DB_PATH, init_db
from src.report import (
    indexed_close,
    latest_per_ticker,
    move_pct,
    read_prices,
    read_runs,
)

DB_PATH = os.environ.get("ETL_DB_PATH", DEFAULT_DB_PATH)
STARTER_TICKERS = ["AAPL", "MSFT", "BBL.BK"]
PERIODS = ["5d", "1mo", "3mo", "6mo", "1y"]
MAX_PICK = 8

# Curated groups for the stock picker (same idea as trading-sim's "Help me pick").
STOCK_GROUPS: dict[str, tuple[str, ...]] = {
    "หุ้นไทย (SET)": ("BBL.BK", "KBANK.BK", "SCB.BK", "PTT.BK", "AOT.BK", "CPALL.BK", "ADVANC.BK", "GULF.BK"),
    "เทคยักษ์ใหญ่": ("AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "NVDA", "NFLX"),
    "AI และชิป": ("NVDA", "AMD", "AVGO", "TSM", "MU", "ARM"),
    "ETF": ("SPY", "QQQ", "GLD", "TLT"),
}
# Burgundy family for chart series, distinct enough to tell lines apart, per theme.
SERIES_LIGHT = ["#7B1E3A", "#C2456A", "#E58FA3", "#A0705F", "#4A0F22", "#C08A2E", "#8E5B9A", "#5F7C8A"]
SERIES_DARK = ["#F08FA6", "#C9466C", "#F7CCD6", "#D4A08C", "#E35D7E", "#E0B460", "#B98BC4", "#8FAFBF"]

st.set_page_config(page_title="Financial ETL Pipeline", page_icon="📈", layout="wide")
ss = st.session_state


def is_dark() -> bool:
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def run_count() -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute("SELECT COUNT(*) FROM etl_run_logs").fetchone()[0]


def stored_count() -> int:
    init_db(DB_PATH)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute("SELECT COUNT(*) FROM clean_prices").fetchone()[0]


@st.cache_resource(show_spinner=False)
def bootstrap(db_path: str) -> str | None:
    """First start with an empty database (e.g. a fresh Streamlit Cloud container):
    load the starter tickers once per server process. Returns an error message or None."""
    try:
        run_pipeline(STARTER_TICKERS, period="3mo", db_path=db_path)
    except Exception as e:  # shown on the page; the run log also records FAILED
        return str(e)
    return None


def add_ticker(sym: str) -> None:
    picked = list(ss["picked"])
    if sym in picked:
        picked.remove(sym)
    elif len(picked) < MAX_PICK:
        picked.append(sym)
    ss["picked"] = picked


# ---- data ---------------------------------------------------------------------------------
if stored_count() == 0:
    with st.spinner("ฐานข้อมูลยังว่าง กำลังดึงข้อมูลเริ่มต้น (AAPL, MSFT, BBL.BK ย้อนหลัง 3 เดือน)…"):
        err = bootstrap(DB_PATH)
    if err:
        st.error(f"ดึงข้อมูลเริ่มต้นไม่สำเร็จ: {err}")

prices_all = read_prices(DB_PATH)
stored = sorted(prices_all["ticker"].unique().tolist())

# ---- header -------------------------------------------------------------------------------
st.title("Financial ETL Pipeline")
st.caption("ดึงราคาหุ้นรายวันจาก yfinance → ตรวจและแยกแถวเสีย → คำนวณ daily_return และ SMA 20 → เก็บลง SQLite")

# ---- stock picker -------------------------------------------------------------------------
with st.container(border=True):
    st.subheader("เลือกหุ้น")
    ss.setdefault("picked", stored[:MAX_PICK] or list(STARTER_TICKERS))
    ss["pick_sel"] = list(ss["picked"])
    options = list(dict.fromkeys(stored + [t for g in STOCK_GROUPS.values() for t in g] + list(ss["picked"])))
    st.multiselect(
        "หุ้นที่จะดูและดึงข้อมูล (เลือก หรือพิมพ์ชื่อย่อเอง)", options, key="pick_sel",
        max_selections=MAX_PICK, accept_new_options=True, placeholder="AAPL, PTT.BK …",
        on_change=lambda: ss.update(picked=[t.strip().upper() for t in ss["pick_sel"] if t.strip()]),
    )
    with st.expander("ตัวช่วยเลือกหุ้น", icon=":material/lightbulb:"):
        tab_groups, tab_moves = st.tabs(["ตามกลุ่ม", "ขยับแรง 7 วัน"])
        with tab_groups:
            group = st.segmented_control(
                "กลุ่ม", list(STOCK_GROUPS), default=list(STOCK_GROUPS)[0], key="pick_group",
                label_visibility="collapsed",
            ) or list(STOCK_GROUPS)[0]
            with st.container(horizontal=True, gap="small"):
                for sym in STOCK_GROUPS[group]:
                    st.button(sym, key=f"grp_{sym}", on_click=add_ticker, args=(sym,),
                              type="primary" if sym in ss["picked"] else "secondary")
        with tab_moves:
            st.caption("เรียงหุ้นที่อยู่ในฐานข้อมูลตามขนาดการขยับของราคาปิดใน 7 วันล่าสุด")
            moves = move_pct(prices_all, days=7)
            if moves.empty:
                st.caption("ยังไม่มีข้อมูลพอ")
            with st.container(horizontal=True, gap="small"):
                for row in moves.itertuples():
                    icon = "📈" if row.move_pct >= 0 else "📉"
                    st.button(f"{icon} {row.ticker} {row.move_pct:+.1f}%", key=f"mv_{row.ticker}",
                              on_click=add_ticker, args=(row.ticker,),
                              type="primary" if row.ticker in ss["picked"] else "secondary")

    a, b = st.columns([3, 1], vertical_alignment="bottom")
    with b:
        period = st.selectbox("ช่วงเวลา", PERIODS, index=1, key="period")
    with a:
        go = st.button(f"ดึงข้อมูลล่าสุด ({len(ss['picked'])} ตัว)", type="primary",
                       icon=":material/download:", use_container_width=True, key="run_go",
                       disabled=not ss["picked"])
    if go:
        with st.spinner("กำลังรัน pipeline…"):
            try:
                run_pipeline(list(ss["picked"]), period=period, db_path=DB_PATH)
            except Exception as e:
                st.error(f"รันไม่สำเร็จ: {e}")
            else:
                st.success("รันสำเร็จ ข้อมูลอัปเดตแล้ว")
        prices_all = read_prices(DB_PATH)
        stored = sorted(prices_all["ticker"].unique().tolist())

# ---- what to show -------------------------------------------------------------------------
shown = [t for t in ss["picked"] if t in stored]
if not shown:
    shown = stored
    if ss["picked"]:
        st.info("หุ้นที่เลือกยังไม่มีในฐานข้อมูล กด “ดึงข้อมูลล่าสุด” ก่อน ตอนนี้แสดงทุกตัวที่มีอยู่")
prices = prices_all[prices_all["ticker"].isin(shown)]
runs = read_runs(DB_PATH, limit=20)

# ---- last run -----------------------------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
if runs.empty:
    c1.metric("สถานะรันล่าสุด", "—")
else:
    last = runs.iloc[0]
    c1.metric("สถานะรันล่าสุด", last["status"])
    c2.metric("แถวที่โหลดรอบล่าสุด", int(last["rows_loaded"]))
    c3.metric("แถวที่ถูกปฏิเสธรอบล่าสุด", int(last["rows_rejected"]))
    c4.metric("จำนวนรอบที่รันทั้งหมด", run_count())

# ---- chart --------------------------------------------------------------------------------
st.subheader("ราคาปิดเทียบฐาน 100 ณ วันแรกของแต่ละหุ้น")
if prices.empty:
    st.caption("ยังไม่มีข้อมูลราคา")
else:
    idx = indexed_close(prices)
    idx["trade_date"] = pd.to_datetime(idx["trade_date"])
    palette = SERIES_DARK if is_dark() else SERIES_LIGHT
    color = alt.Color("ticker:N", title="หุ้น",
                      scale=alt.Scale(domain=shown, range=palette[: max(1, len(shown))]))
    chart = (
        alt.Chart(idx)
        .mark_line(point=alt.OverlayMarkDef(size=18), strokeWidth=2)
        .encode(
            x=alt.X("trade_date:T", title=None, axis=alt.Axis(format="%d %b")),
            y=alt.Y("index:Q", title="ดัชนี (วันแรก = 100)", scale=alt.Scale(zero=False)),
            color=color,
            tooltip=[alt.Tooltip("ticker:N", title="หุ้น"),
                     alt.Tooltip("trade_date:T", title="วันที่", format="%d %b %Y"),
                     alt.Tooltip("index:Q", title="ดัชนี", format=".2f")],
        )
    )
    base_line = alt.Chart(pd.DataFrame({"y": [100]})).mark_rule(strokeDash=[4, 3], opacity=0.5).encode(y="y:Q")
    st.altair_chart(chart + base_line, use_container_width=True)
    st.caption("ทุกหุ้นเริ่มที่ 100 ในวันแรกที่มีข้อมูล เพื่อเทียบการเคลื่อนไหวของหุ้นที่ราคาต่างระดับกันได้")

# ---- tables -------------------------------------------------------------------------------
left, right = st.columns([3, 2])
with left:
    st.subheader("ราคาล่าสุดต่อหุ้น")
    latest = latest_per_ticker(prices)
    for col in ["close", "daily_return", "sma_20"]:
        latest[col] = pd.to_numeric(latest[col], errors="coerce")
    latest["daily_return"] = latest["daily_return"] * 100
    st.dataframe(
        latest, hide_index=True, use_container_width=True,
        column_config={
            "ticker": "หุ้น", "trade_date": "วันที่ล่าสุด",
            "close": st.column_config.NumberColumn("ปิด", format="%.2f"),
            "daily_return": st.column_config.NumberColumn("เปลี่ยนรายวัน %", format="%+.2f"),
            "sma_20": st.column_config.NumberColumn("SMA 20", format="%.2f"),
            "days": st.column_config.NumberColumn("จำนวนวัน"),
        },
    )
    st.caption("SMA 20 ว่างเมื่อหุ้นนั้นยังมีข้อมูลไม่ครบ 20 วัน")
with right:
    st.subheader("ประวัติการรัน ETL")
    runs_view = runs[["run_id", "run_timestamp", "status", "rows_extracted", "rows_loaded", "rows_rejected"]].copy()
    runs_view["run_timestamp"] = runs_view["run_timestamp"].str.slice(0, 16).str.replace("T", " ")
    st.dataframe(
        runs_view,
        hide_index=True, use_container_width=True,
        column_config={"run_id": "รอบ", "run_timestamp": "เวลา (UTC)", "status": "สถานะ",
                       "rows_extracted": "ดึง", "rows_loaded": "โหลด", "rows_rejected": "ปฏิเสธ"},
    )

rejected_path = os.path.join(os.path.dirname(DB_PATH) or ".", "rejected_rows.csv")
if os.path.exists(rejected_path):
    with st.expander("แถวที่ถูกปฏิเสธครั้งล่าสุด (data/rejected_rows.csv)"):
        st.dataframe(pd.read_csv(rejected_path), hide_index=True, use_container_width=True)
