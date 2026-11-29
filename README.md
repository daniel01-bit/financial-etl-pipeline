# financial-etl-pipeline

ETL pipeline ขนาดเล็กที่ **เขียนเองด้วยมือ** (Python + Pandas + SQLite): ดึงราคาหุ้นรายวันจาก `yfinance` → ตรวจและแยกแถวเสีย → โหลดลง SQLite แบบรันซ้ำได้โดยข้อมูลไม่ซ้ำ พร้อมบันทึกผลทุกรอบ

---

## สถานะจริง

| ส่วน | ไฟล์ | ทำอะไรได้ |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | ดึง OHLCV ราย ticker, แปลงวันที่เป็น `YYYY-MM-DD` (UTC), ticker ที่พังถูกข้ามและ log ไว้ ไม่ทำให้ทั้งรอบล่ม |
| Transform | `src/transform.py` | แยกแถวเสีย (ค่าว่าง, `close <= 0`, ซ้ำ `(ticker, trade_date)`, `high < low`) ไปไว้ `data/rejected_rows.csv` แล้วคำนวณ `daily_return` และ `sma_20` แยกต่อ ticker |
| Load | `src/load.py` | 3 ตาราง: `raw_prices` (เก็บดิบแบบ append), `clean_prices` (`PRIMARY KEY (ticker, trade_date)` + `ON CONFLICT DO UPDATE` + `CHECK (close > 0 AND high >= low)`), `etl_run_logs` (จำนวนแถว/สถานะ/ข้อความ error ต่อรอบ) |
| Orchestrator | `main.py` | รัน Extract → Transform → Load ใน transaction เดียว; ถ้าพังจะบันทึก `FAILED` ลง `etl_run_logs` แล้ว raise ต่อ |
| Tests | `tests/` | 9 `pytest` tests (ผ่านทั้งหมด): กฎ reject ทุกแบบ, `daily_return` ไม่ข้าม ticker, upsert รันซ้ำไม่ซ้ำ, CHECK constraint, run log |

---

## วิธีรัน

```powershell
python -m pip install -r requirements.txt
python main.py          # ดึง AAPL, MSFT, BBL.BK, INVALID123 ช่วง 1 เดือน -> data/financial_etl.db
python -m pytest -q     # 9 tests ไม่ต้องต่อเน็ต
```

ตัวอย่าง query หลังรัน:

```sql
SELECT ticker, trade_date, close, daily_return
FROM clean_prices
ORDER BY ticker, trade_date DESC
LIMIT 10;

SELECT run_id, status, rows_extracted, rows_loaded, rows_rejected
FROM etl_run_logs
ORDER BY run_id DESC;
```

---

## ข้อจำกัดที่รู้อยู่

- **ราคาเก็บเป็น `REAL` (float)** — พอสำหรับราคาหุ้นเพื่อการวิเคราะห์ แต่ไม่เหมาะกับยอดเงินบัญชี
- **`sma_20` คำนวณจากข้อมูลในรอบนั้นเท่านั้น** — ถ้ารันแบบ `period="1mo"` (~20 วันทำการ) ค่าจะเป็น `NULL` เกือบทั้งหมด และถ้ารันทีละช่วงสั้นๆ ค่าที่ upsert ทับจะคำนวณจากประวัติไม่ครบ
- `raw_prices` เป็น append-only จึงมีแถวซ้ำเมื่อรันหลายรอบ (ตั้งใจเก็บเป็นประวัติดิบ)
- ticker และช่วงเวลายังฝังอยู่ใน `main.py` ยังไม่มี CLI

---

## แนวทางพัฒนาต่อ

1. คำนวณ `sma_20` จาก `clean_prices` ในฐานข้อมูล (SQL window function `AVG(close) OVER (PARTITION BY ticker ORDER BY trade_date ROWS 19 PRECEDING)`) แทนการคำนวณใน batch
2. เพิ่ม CLI (`argparse`) รับ `--tickers` และ `--period`
3. เพิ่มเทสต์ end-to-end ของ `run_pipeline()` โดย mock `extract_stock_data`
4. เพิ่มไฟล์ `sql/analytics.sql` ตัวอย่าง query (top movers, cumulative return)
