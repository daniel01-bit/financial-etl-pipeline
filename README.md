# financial-etl-pipeline

ETL pipeline ขนาดเล็กที่ **เขียนเองด้วยมือ** (Python + Pandas + SQLite): ดึงราคาหุ้นรายวันจาก `yfinance` → ตรวจและแยกแถวเสีย → โหลดลง SQLite แบบรันซ้ำได้โดยข้อมูลไม่ซ้ำ พร้อมบันทึกผลทุกรอบ

---

## สถานะจริง

| ส่วน | ไฟล์ | ทำอะไรได้ |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | ดึง OHLCV ราย ticker, แปลงวันที่เป็น `YYYY-MM-DD` (UTC), ticker ที่พังถูกข้ามและ log ไว้ ไม่ทำให้ทั้งรอบล่ม |
| Transform | `src/transform.py` | แยกแถวเสีย (ค่าว่าง, ราคา `<= 0`, `high < low`, OHLC ขัดกัน, volume ติดลบ, ซ้ำ `(ticker, trade_date)`) ไปไว้ `data/rejected_rows.csv` พร้อมคอลัมน์ `reject_reason` แล้วคำนวณ `daily_return` และ `sma_20` แยกต่อ ticker โดยใช้ประวัติที่เก็บไว้ใน `clean_prices` ต่อหน้า batch ด้วย |
| Load | `src/load.py` | 3 ตาราง: `raw_prices` (เก็บดิบแบบ append), `clean_prices` (`PRIMARY KEY (ticker, trade_date)` + `ON CONFLICT DO UPDATE` + `CHECK (close > 0 AND high >= low)`), `etl_run_logs` (จำนวนแถว/สถานะ/ข้อความ error ต่อรอบ) |
| Orchestrator | `main.py` | รัน Extract → Transform → Load ใน transaction เดียว; ถ้าพัง หรือไม่ได้ข้อมูลเลยสักตัว จะบันทึก `FAILED` ลง `etl_run_logs` แล้ว raise ต่อ |
| Tests | `tests/` | 15 `pytest` tests (ผ่านทั้งหมด) รันอัตโนมัติด้วย GitHub Actions (`.github/workflows/ci.yml`): กฎ reject ทุกแบบ, `daily_return` ไม่ข้าม ticker, upsert รันซ้ำไม่ซ้ำ, CHECK constraint, run log, รันซ้ำช่วงวันที่ทับกันแล้ว indicator ไม่หาย (end-to-end ผ่าน `run_pipeline()` โดย mock `extract_stock_data`) |

---

## วิธีรัน

```powershell
python -m pip install -r requirements.txt
python main.py          # ดึง AAPL, MSFT, BBL.BK, INVALID123 ช่วง 1 เดือน -> data/financial_etl.db
python -m pytest -q     # 15 tests ไม่ต้องต่อเน็ต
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
- **รันครั้งแรกยังได้ `sma_20` เป็น `NULL` ใน 19 วันแรกของแต่ละ ticker** (ยังไม่มีประวัติพอ) — รอบถัดไปจะดึงประวัติจาก `clean_prices` มาคำนวณต่อ และ upsert จะไม่เขียน `NULL` ทับค่า indicator ที่มีอยู่แล้ว
- ถ้ามีช่วงวันที่หายไประหว่างข้อมูลที่เก็บไว้กับ batch ใหม่ `daily_return` ของวันแรกจะเทียบกับราคาปิดล่าสุดที่มี
- `raw_prices` เป็น append-only จึงมีแถวซ้ำเมื่อรันหลายรอบ (ตั้งใจเก็บเป็นประวัติดิบ)
- ticker และช่วงเวลายังฝังอยู่ใน `main.py` ยังไม่มี CLI

---

## แนวทางพัฒนาต่อ

1. เพิ่ม CLI (`argparse`) รับ `--tickers` และ `--period`
2. เพิ่มไฟล์ `sql/analytics.sql` ตัวอย่าง query (top movers, cumulative return)
