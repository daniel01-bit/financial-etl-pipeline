"""Streamlit dashboard for financial-etl-pipeline.

Run locally:  python -m streamlit run app.py

Two databases, kept apart:
- scheduled: the copy the scheduled ETL run saves on the `data` branch. Downloaded on start,
  cached for 1 hour, and only read here (ETL_DATA_DB_URL, ETL_SCHEDULED_DB_PATH).
- trial: what the in-app fetch button writes, labelled as trial data (ETL_TRIAL_DB_PATH).
  If the download fails, the app falls back to the old bootstrap into this database.
"""

import os
import sqlite3
from contextlib import closing

import altair as alt
import pandas as pd
import streamlit as st

from main import run_pipeline
from src.data_source import (
    DATA_BRANCH_DB_URL,
    download_db,
    format_bangkok,
    last_success_time,
)
from src.load import init_db
from src.report import (
    indexed_close,
    latest_per_ticker,
    move_pct,
    read_prices,
    read_runs,
)

DATA_DB_URL = os.environ.get("ETL_DATA_DB_URL", DATA_BRANCH_DB_URL)
SCHEDULED_DB_PATH = os.environ.get("ETL_SCHEDULED_DB_PATH", "data/scheduled_etl.db")
TRIAL_DB_PATH = os.environ.get("ETL_TRIAL_DB_PATH", "data/trial_etl.db")
SOURCE_LABELS = {"scheduled": "ข้อมูลจาก scheduled ETL", "trial": "ข้อมูลทดลอง (ดึงเองในแอป)"}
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
# Burgundy family for chart series, distinct enough to tell lines apart, per mode.
SERIES_LIGHT = ["#7B1E3A", "#C2456A", "#E58FA3", "#A0705F", "#4A0F22", "#C08A2E", "#8E5B9A", "#5F7C8A"]
SERIES_DARK = ["#F08FA6", "#C9466C", "#F7CCD6", "#D4A08C", "#E35D7E", "#E0B460", "#B98BC4", "#8FAFBF"]

# Streamlit cannot switch themes from code, so the dark-mode switch restyles the page with CSS.
# Colours match the burgundy light theme in .streamlit/config.toml.
DARK_BG, DARK_PANEL, DARK_TEXT, DARK_MUTED, DARK_BORDER, DARK_ACCENT = (
    "#1A1214", "#2A1C20", "#F2E9EA", "#C9B5B9", "#4A3036", "#E07A92")
DARK_CSS = f"""
<style>
.stApp, [data-testid="stHeader"], [data-testid="stBottom"] > div {{ background: {DARK_BG}; color: {DARK_TEXT}; }}
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp li, .stApp label, .stApp summary,
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] * {{ color: {DARK_TEXT}; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {DARK_MUTED}; }}
[data-testid="stHeader"] button, [data-testid="stHeader"] span {{ color: {DARK_TEXT}; }}
.stApp [data-testid="stVerticalBlockBorderWrapper"], .stApp [data-testid="stExpander"] details,
.stApp [data-testid="stLayoutWrapper"] > div[height] {{ border-color: {DARK_BORDER}; }}
.stApp [data-testid="stExpander"] details {{ background: {DARK_BG}; }}
.stApp [data-testid="stMultiSelect"] [role="group"], .stApp [data-testid="stSelectbox"] [role="group"],
.stApp input {{ background: {DARK_PANEL}; color: {DARK_TEXT}; border-color: {DARK_BORDER}; }}
.stApp [role="group"] svg {{ color: {DARK_MUTED}; }}
[role="listbox"], [role="option"] {{ background: {DARK_PANEL}; color: {DARK_TEXT}; }}
[role="option"]:hover, [role="option"][data-focused] {{ background: {DARK_BORDER}; }}
.stApp button[kind="secondary"], .stApp button[data-testid="stBaseButton-secondary"] {{
  background: {DARK_PANEL}; color: {DARK_TEXT}; border-color: {DARK_BORDER}; }}
.stApp button[data-testid="stBaseButton-primary"] {{ background: {DARK_ACCENT}; border-color: {DARK_ACCENT}; }}
.stApp button[data-testid="stBaseButton-primary"] * {{ color: {DARK_BG}; }}
/* Tables draw on a canvas with the light theme: invert them, then turn the hue back. */
.stApp [data-testid="stDataFrame"] {{ filter: invert(0.92) hue-rotate(180deg); }}
.stApp [data-testid="stTab"][aria-selected="false"] p {{ color: {DARK_MUTED}; }}
.stApp button[data-variant="segmented_control"] {{ background: {DARK_PANEL}; border-color: {DARK_BORDER}; }}
.stApp button[data-variant="segmented_control"] p {{ color: {DARK_MUTED}; }}
.stApp button[data-variant="segmented_control"][aria-checked="true"] {{ background: {DARK_BORDER}; }}
.stApp button[data-variant="segmented_control"][aria-checked="true"] p {{ color: {DARK_TEXT}; }}
</style>
"""

st.set_page_config(page_title="Financial ETL Pipeline", page_icon="📈", layout="wide")
ss = st.session_state


def run_count(db_path: str) -> int:
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM etl_run_logs").fetchone()[0]


def stored_count(db_path: str) -> int:
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM clean_prices").fetchone()[0]


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_scheduled_db(url: str, dest: str) -> str:
    """Download the scheduled run's database at most once an hour. A failure raises and is not cached."""
    return download_db(url, dest)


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
init_db(TRIAL_DB_PATH)
if not ss.get("remote_error"):  # one failed download per session is enough; reload the page to retry
    if not os.path.exists(SCHEDULED_DB_PATH):
        fetch_scheduled_db.clear()
    try:
        with st.spinner("กำลังโหลดข้อมูลล่าสุดจาก scheduled ETL…"):
            fetch_scheduled_db(DATA_DB_URL, SCHEDULED_DB_PATH)
    except Exception as e:
        ss["remote_error"] = str(e) or type(e).__name__
remote_error = ss.get("remote_error")

if remote_error and stored_count(TRIAL_DB_PATH) == 0:
    with st.spinner("ฐานข้อมูลยังว่าง กำลังดึงข้อมูลเริ่มต้น (AAPL, MSFT, BBL.BK ย้อนหลัง 3 เดือน)…"):
        err = bootstrap(TRIAL_DB_PATH)
    if err:
        st.error(f"ดึงข้อมูลเริ่มต้นไม่สำเร็จ: {err}")

if "source_next" in ss:  # set by the fetch button; applied before the source switch is drawn
    ss["source"] = ss.pop("source_next")
if remote_error:
    ss["source"] = "trial"
ss.setdefault("source", "scheduled")
source = ss["source"]
DB_PATH = SCHEDULED_DB_PATH if source == "scheduled" else TRIAL_DB_PATH

prices_all = read_prices(DB_PATH)
stored = sorted(prices_all["ticker"].unique().tolist())

# ---- header -------------------------------------------------------------------------------
title_col, mode_col = st.columns([5, 1], vertical_alignment="center")
title_col.title("Financial ETL Pipeline")
dark = mode_col.toggle("โหมดมืด", key="dark_mode")
if dark:
    st.markdown(DARK_CSS, unsafe_allow_html=True)
st.caption("ดึงราคาหุ้นรายวันจาก yfinance → ตรวจและแยกแถวเสีย → คำนวณ daily_return และ SMA 20 → เก็บลง SQLite")

# ---- data source --------------------------------------------------------------------------
if remote_error:
    st.warning(f"โหลดข้อมูลจาก scheduled ETL (branch data) ไม่สำเร็จ: {remote_error}  \n"
               "ตอนนี้แสดงข้อมูลที่แอปดึงเองแทน ซึ่งไม่ใช่ผลของ scheduled run รีเฟรชหน้าเพื่อลองโหลดใหม่",
               icon=":material/cloud_off:")
else:
    st.segmented_control("แหล่งข้อมูล", list(SOURCE_LABELS), format_func=SOURCE_LABELS.get,
                         key="source", required=True)
last_ok = last_success_time(DB_PATH)
updated = format_bangkok(last_ok) if last_ok else "—"
if source == "scheduled":
    st.markdown(f"**ข้อมูลล่าสุด ณ** {updated}")
    st.caption("ข้อมูลจาก GitHub Actions ที่รันตามเวลาทุกวันทำการ (ไฟล์บน branch `data`) "
               "แอปอ่านอย่างเดียว และโหลดใหม่ทุก 1 ชั่วโมง")
else:
    st.warning(f"**ข้อมูลทดลอง** ข้อมูลล่าสุด ณ {updated}  \n"
               "เป็นข้อมูลที่ดึงจากปุ่มในแอปนี้ เก็บในฐานข้อมูลทดลองแยกต่างหาก "
               "ไม่ใช่ข้อมูลจาก scheduled run", icon=":material/science:")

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
        go = st.button(f"ดึงข้อมูลทดลอง ({len(ss['picked'])} ตัว)", type="primary",
                       icon=":material/download:", use_container_width=True, key="run_go",
                       disabled=not ss["picked"])
    st.caption("ปุ่มนี้เขียนลงฐานข้อมูลทดลองแยกต่างหาก ไม่แตะข้อมูลจาก scheduled run")
    if go:
        bar = st.progress(0.0, text="เริ่มดึงข้อมูล…")

        def show_progress(done: int, total: int, ticker: str) -> None:
            # fetching is ~90% of the run; the last 10% is transform + load
            bar.progress(0.9 * done / total, text=f"ดึงข้อมูล {ticker} ({done}/{total})")

        try:
            run_pipeline(list(ss["picked"]), period=period, db_path=TRIAL_DB_PATH, on_progress=show_progress)
        except Exception as e:
            bar.empty()
            st.error(f"รันไม่สำเร็จ: {e}")
        else:
            bar.progress(1.0, text="ดึงข้อมูลเสร็จแล้ว")
            ss["source_next"] = "trial"  # show what was just fetched, under the trial label
            st.rerun()

# ---- what to show -------------------------------------------------------------------------
shown = [t for t in ss["picked"] if t in stored]
if not shown:
    shown = stored
    if ss["picked"]:
        st.info("หุ้นที่เลือกยังไม่มีในข้อมูลชุดนี้ กด “ดึงข้อมูลทดลอง” เพื่อดึงเอง ตอนนี้แสดงทุกตัวที่มีอยู่")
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
    c4.metric("จำนวนรอบที่รันทั้งหมด", run_count(DB_PATH))

# ---- chart --------------------------------------------------------------------------------
st.subheader("ราคาปิดเทียบฐาน 100 ณ วันแรกของแต่ละหุ้น")
if prices.empty:
    st.caption("ยังไม่มีข้อมูลราคา")
else:
    idx = indexed_close(prices)
    idx["trade_date"] = pd.to_datetime(idx["trade_date"])
    palette = SERIES_DARK if dark else SERIES_LIGHT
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
    base_line = alt.Chart(pd.DataFrame({"y": [100]})).mark_rule(
        strokeDash=[4, 3], opacity=0.5, color=DARK_MUTED if dark else "#7A6066").encode(y="y:Q")
    layered = chart + base_line
    if dark:
        layered = (
            layered.configure(background="transparent")
            .configure_axis(labelColor=DARK_MUTED, titleColor=DARK_MUTED, gridColor=DARK_BORDER, domainColor=DARK_BORDER)
            .configure_legend(labelColor=DARK_TEXT, titleColor=DARK_TEXT)
            .configure_view(stroke=None)
        )
    st.altair_chart(layered, use_container_width=True)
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

rejected_path = os.path.join(os.path.dirname(TRIAL_DB_PATH) or ".", "rejected_rows.csv")
if source == "trial" and os.path.exists(rejected_path):
    with st.expander("แถวที่ถูกปฏิเสธครั้งล่าสุด (data/rejected_rows.csv)"):
        st.dataframe(pd.read_csv(rejected_path), hide_index=True, use_container_width=True)
