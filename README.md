# financial-etl-pipeline

🇹🇭 ภาษาไทย | [🇬🇧 English](README.en.md)

ETL pipeline ขนาดเล็ก (Python + Pandas + SQLite): ดึงราคาหุ้นรายวันจาก `yfinance` → ตรวจและแยกแถวเสีย → คำนวณ `daily_return` และ `sma_20` → โหลดลง SQLite แบบรันซ้ำได้โดยข้อมูลไม่ซ้ำ พร้อมบันทึกผลของทุกรอบ

```text
yfinance ──► extract ──► transform ──► load ──► data/financial_etl.db
                             │                    ├─ raw_prices      (ข้อมูลดิบ)
                             │                    ├─ clean_prices    (ข้อมูลสะอาด + indicator)
                             ▼                    └─ etl_run_logs    (ผลของแต่ละรอบ)
                  data/rejected_rows.csv
                  (แถวเสีย + เหตุผล)
```

---

## สถานะปัจจุบัน

ใช้งานได้ครบตั้งแต่ต้นจนปลาย มีเทสต์ 18 ตัวและ CI (`pytest` + `ruff`) ต้องมีอินเทอร์เน็ตเฉพาะตอนรัน pipeline จริง (เทสต์ไม่ต้องต่อเน็ต)

| ส่วน | ไฟล์ | ทำอะไร |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | ดึง OHLCV รายตัว แปลงวันที่เป็น `YYYY-MM-DD` ตามเวลาท้องถิ่นของตลาด (ไม่แปลงเป็น UTC จึงไม่เลื่อนวัน) ticker ที่ดึงไม่ได้จะถูกข้ามและ log ไว้ ไม่ทำให้ทั้งรอบล่ม |
| Transform | `src/transform.py` | แยกแถวเสีย 6 แบบไปไว้ `data/rejected_rows.csv` พร้อมคอลัมน์ `reject_reason`: `null_value`, `non_positive_price`, `high_lt_low`, `ohlc_inconsistent`, `negative_volume`, `duplicate_key` แล้วคำนวณ `daily_return` และ `sma_20` (20 วัน) แยกต่อ ticker โดยใช้ประวัติที่เก็บไว้ใน `clean_prices` ต่อหน้า batch |
| Load | `src/load.py` | 3 ตาราง: `raw_prices` (เก็บดิบแบบ append), `clean_prices` (`PRIMARY KEY (ticker, trade_date)`, upsert ด้วย `ON CONFLICT DO UPDATE`, `CHECK (close > 0 AND high >= low)`, ไม่เขียน `NULL` ทับค่า indicator ที่มีอยู่), `etl_run_logs` |
| Orchestrator | `main.py` | รัน Extract → Transform → Load; โหลดข้อมูลและบันทึก log ใน transaction เดียว ถ้าพังหรือไม่ได้ข้อมูลเลยสักตัว จะบันทึกสถานะ `FAILED` พร้อมข้อความ error แล้ว raise ต่อ รับ `--tickers` และ `--period` |

---

## วิธีใช้งาน

ทดสอบกับ Python 3.12 ใน CI

```powershell
python -m pip install -r requirements.txt

python main.py                                          # ค่าเริ่มต้น: AAPL MSFT BBL.BK INVALID123, 1 เดือน
python main.py --tickers AAPL TSLA --period 5d          # ระบุหุ้นและช่วงเวลาเอง
python main.py --help
```

ตัวอย่าง query วิเคราะห์ข้อมูลอยู่ที่ `sql/analytics.sql`

`--period` ใช้ค่าตาม `yfinance` เช่น `5d`, `1mo`, `6mo`, `1y` (`INVALID123` ในค่าเริ่มต้นตั้งใจให้ดึงไม่ได้ เพื่อสาธิตการข้าม ticker ที่พัง)

ไฟล์ที่ได้: `data/financial_etl.db`, `data/rejected_rows.csv` (เขียนเฉพาะรอบที่มีแถวเสีย และเขียนทับของเดิม), `logs/etl.log`

### ตัวอย่าง query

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

## เทสต์ CI และ lint

```powershell
python -m pytest -q          # 18 tests ไม่ต้องต่อเน็ต
python -m ruff check .       # lint (กฎ E4, E7, E9, F, I ใน ruff.toml)
```

GitHub Actions (`.github/workflows/ci.yml`) รัน `ruff check .` และ `pytest -q` ทุกครั้งที่ push เข้า `main` และทุก pull request เทสต์ครอบคลุม: กฎ reject, `daily_return` ไม่ข้าม ticker, upsert และการรันซ้ำ, CHECK constraint, run log, รันซ้ำช่วงวันที่ทับกันแล้ว indicator ไม่หาย, รันที่ไม่ได้ข้อมูลเลยเป็น `FAILED`, ticker ที่ raise ถูกข้าม, วันที่ตามเวลาท้องถิ่น และ CLI

---

## ข้อจำกัดที่รู้อยู่

- **ราคาเก็บเป็น `REAL` (float)** เหมาะกับการวิเคราะห์ราคาหุ้น แต่ไม่เหมาะกับยอดเงินบัญชี
- **รันครั้งแรกได้ `sma_20` เป็น `NULL` ใน 19 วันแรกของแต่ละ ticker** (ยังไม่มีประวัติพอ) รอบถัดไปจะใช้ประวัติจาก `clean_prices` คำนวณต่อ
- ถ้ามีช่วงวันที่หายไประหว่างข้อมูลที่เก็บไว้กับ batch ใหม่ `daily_return` ของวันแรกจะเทียบกับราคาปิดล่าสุดที่มี
- `raw_prices` เป็น append-only จึงมีแถวซ้ำเมื่อรันหลายรอบ (ตั้งใจเก็บเป็นประวัติดิบ)
- `data/rejected_rows.csv` ถูกเขียนทับทุกครั้งที่มีแถวเสีย และไม่ถูกลบเมื่อรอบถัดไปไม่มีแถวเสีย
- ถ้า `init_db` ล้ม (เช่น เปิดไฟล์ฐานข้อมูลไม่ได้) จะยังไม่มีบันทึก `FAILED` ใน `etl_run_logs`
- retry/backoff มีสูงสุด 3 ครั้ง (รอ 1s, 2s) ถ้ายังล้ม ticker นั้นจะถูกข้ามและ log ไว้ในรอบนั้น
- การตั้งเวลารันอัตโนมัติเป็นขั้นตอนตั้งค่าเอง (เช่น Windows Task Scheduler เรียก `python main.py`) ยังไม่ได้ทำเป็นโค้ดใน repo

---

## แนวทางพัฒนาต่อ

1. ตั้งเวลารันอัตโนมัติ (เช่น Windows Task Scheduler)
2. เพิ่ม query ใน `sql/analytics.sql` (เช่น cumulative return)
3. ย้ายค่าตั้งต้นไปไฟล์ config / `.env`

---

## หมายเหตุการพัฒนา

โปรเจกต์นี้พัฒนาโดยเจ้าของ repo โดยมี AI ช่วยไกด์และรีวิว บางส่วนเขียนด้วยความช่วยเหลือของ Claude ได้แก่ การคำนวณ indicator จากประวัติที่เก็บไว้ (`history_df`/`_add_indicators`), การทำให้รันที่ไม่ได้ข้อมูลเป็น `FAILED` และ workflow ของ CI
