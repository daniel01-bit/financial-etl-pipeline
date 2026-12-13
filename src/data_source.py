"""Get the database that the scheduled ETL run (GitHub Actions) saves on the `data` branch."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen

DATA_BRANCH_DB_URL = (
    "https://raw.githubusercontent.com/daniel01-bit/financial-etl-pipeline/data/financial_etl.db"
)
SQLITE_HEADER = b"SQLite format 3\x00"
BANGKOK = timezone(timedelta(hours=7))  # Thailand has no daylight saving time


def download_db(url: str, dest: str, timeout: float = 15.0) -> str:
    """Download a SQLite file to dest and return dest.

    The file is written to dest + ".tmp" first and checked (SQLite header and a
    clean_prices table) before it replaces dest, so a bad download never
    overwrites a good copy. Raises on any network or file problem.
    """
    with urlopen(url, timeout=timeout) as resp:
        data = resp.read()
    if not data.startswith(SQLITE_HEADER):
        raise ValueError("ไฟล์ที่ดาวน์โหลดมาไม่ใช่ฐานข้อมูล SQLite")

    dest_dir = os.path.dirname(dest)
    if dest_dir:
        os.makedirs(dest_dir, exist_ok=True)
    tmp = dest + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        with closing(sqlite3.connect(tmp)) as conn:
            conn.execute("SELECT 1 FROM clean_prices LIMIT 1").fetchall()
            conn.execute("SELECT 1 FROM etl_run_logs LIMIT 1").fetchall()
    except sqlite3.DatabaseError as e:
        os.remove(tmp)
        raise ValueError(f"ฐานข้อมูลที่ดาวน์โหลดมาไม่มีตารางที่ต้องใช้: {e}") from e
    os.replace(tmp, dest)
    return dest


def last_success_time(db_path: str) -> datetime | None:
    """Time of the newest SUCCESS run in etl_run_logs, in UTC, or None if there is none."""
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT run_timestamp FROM etl_run_logs WHERE status = 'SUCCESS'"
            " ORDER BY run_id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    ts = datetime.fromisoformat(row[0])
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def format_bangkok(ts: datetime) -> str:
    """e.g. '2026-12-12 19:22 (เวลาไทย)'."""
    return ts.astimezone(BANGKOK).strftime("%Y-%m-%d %H:%M") + " (เวลาไทย)"
