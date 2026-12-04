# financial-etl-pipeline

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://financial-etl-pipeline.streamlit.app/)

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

ใช้งานได้ครบตั้งแต่ต้นจนปลาย มีเทสต์ 31 ตัวและ CI (`pytest` + `ruff`) ต้องมีอินเทอร์เน็ตเฉพาะตอนรัน pipeline จริง (เทสต์ไม่ต้องต่อเน็ต)

| ส่วน | ไฟล์ | ทำอะไร |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | ดึง OHLCV รายตัว แปลงวันที่เป็น `YYYY-MM-DD` ตามเวลาท้องถิ่นของตลาด (ไม่แปลงเป็น UTC จึงไม่เลื่อนวัน) ticker ที่ดึงไม่ได้จะถูกข้ามและ log ไว้ ไม่ทำให้ทั้งรอบล่ม |
| Transform | `src/transform.py` | แยกแถวเสีย 6 แบบไปไว้ `data/rejected_rows.csv` พร้อมคอลัมน์ `reject_reason`: `null_value`, `non_positive_price`, `high_lt_low`, `ohlc_inconsistent`, `negative_volume`, `duplicate_key` แล้วคำนวณ `daily_return` และ `sma_20` (20 วัน) แยกต่อ ticker โดยใช้ประวัติที่เก็บไว้ใน `clean_prices` ต่อหน้า batch |
| Load | `src/load.py` | 3 ตาราง: `raw_prices` (เก็บดิบแบบ append), `clean_prices` (`PRIMARY KEY (ticker, trade_date)`, upsert ด้วย `ON CONFLICT DO UPDATE`, `CHECK (close > 0 AND high >= low)`, ไม่เขียน `NULL` ทับค่า indicator ที่มีอยู่), `etl_run_logs` |
| Orchestrator | `main.py` | รัน Extract → Transform → Load; โหลดข้อมูลและบันทึก log ใน transaction เดียว ถ้าพังหรือไม่ได้ข้อมูลเลยสักตัว จะบันทึกสถานะ `FAILED` พร้อมข้อความ error แล้ว raise ต่อ รับ `--tickers` และ `--period` |
| Report | `src/report.py` | ฟังก์ชันอ่านอย่างเดียวสำหรับหน้าแอป: อ่าน `clean_prices`/`etl_run_logs`, ราคาล่าสุดต่อหุ้น, ราคาปิดเทียบฐาน 100, การขยับของราคาใน 7 วัน |
| Dashboard | `app.py` | แอป Streamlit ธีมเบอร์กันดี มีสวิตช์โหมดมืด: ตัวเลือกหุ้น (เลือกหรือพิมพ์เอง, ตัวช่วยเลือกตามกลุ่ม, หุ้นที่ขยับแรง 7 วัน), ปุ่มรัน pipeline, สรุปรอบล่าสุด, กราฟ, ตารางราคาล่าสุด, ประวัติการรัน และแถวที่ถูกปฏิเสธ |

---

## วิธีใช้งาน

ทดสอบกับ Python 3.12 ใน CI

```powershell
python -m pip install -r requirements.txt

python main.py                                          # ค่าเริ่มต้น: AAPL MSFT BBL.BK INVALID123, 1 เดือน
python main.py --tickers AAPL TSLA --period 5d          # ระบุหุ้นและช่วงเวลาเอง
python main.py --help
```

ตัวอย่าง query วิเคราะห์ข้อมูลอยู่ที่ `sql/analytics.sql` มี 6 ข้อ: (1) ราคาล่าสุดของแต่ละหุ้น (2) ราคาปิดและปริมาณซื้อขายเฉลี่ย (3) 3 วันที่ผลตอบแทนสูงสุด (4) ประวัติการรัน ETL 10 รอบล่าสุด (5) max drawdown และ drawdown ปัจจุบัน (6) สรุปคุณภาพข้อมูลรายวันจาก `etl_run_logs` (วันที่ตามเวลาไทย) รันทั้งไฟล์ได้ด้วย:

```powershell
python -c "import sqlite3,pandas as pd; c=sqlite3.connect('data/financial_etl.db'); [print(pd.read_sql(s,c),'\n') for s in open('sql/analytics.sql',encoding='utf-8').read().split(';') if s.strip()]"
```

`--period` ใช้ค่าตาม `yfinance` เช่น `5d`, `1mo`, `6mo`, `1y` (`INVALID123` ในค่าเริ่มต้นตั้งใจให้ดึงไม่ได้ เพื่อสาธิตการข้าม ticker ที่พัง)

### Dashboard (Streamlit)

```powershell
python -m streamlit run app.py
```

เปิดที่ http://localhost:8501 ถ้าฐานข้อมูลยังว่าง แอปจะดึง AAPL, MSFT, BBL.BK ย้อนหลัง 3 เดือนให้หนึ่งครั้ง เลือกหุ้นได้สูงสุด 8 ตัว แล้วกด “ดึงข้อมูลล่าสุด” เพื่อรัน pipeline กับหุ้นที่เลือก เปลี่ยนที่อยู่ฐานข้อมูลได้ด้วยตัวแปร `ETL_DB_PATH`

แอปนี้ deploy ไว้ที่ https://financial-etl-pipeline.streamlit.app/ (Streamlit Community Cloud จาก branch `main`)

**ขึ้น Streamlit Community Cloud:** ที่ share.streamlit.io เลือก Create app → repo `daniel01-bit/financial-etl-pipeline`, branch `main`, ไฟล์ `app.py` (Advanced settings: Python 3.12) → Deploy เครื่องบนคลาวด์ไม่เก็บไฟล์ถาวร ฐานข้อมูลจะเริ่มใหม่ทุกครั้งที่แอปถูกรีสตาร์ต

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
python -m pytest -q          # 29 tests ไม่ต้องต่อเน็ต
python -m ruff check .       # lint (กฎ E4, E7, E9, F, I ใน ruff.toml)
```

GitHub Actions (`.github/workflows/ci.yml`) รัน `ruff check .` และ `pytest -q` ทุกครั้งที่ push เข้า `main` และทุก pull request เทสต์ครอบคลุม: กฎ reject, `daily_return` ไม่ข้าม ticker, upsert และการรันซ้ำ, CHECK constraint, run log, รันซ้ำช่วงวันที่ทับกันแล้ว indicator ไม่หาย, รันที่ไม่ได้ข้อมูลเลยเป็น `FAILED`, ticker ที่ raise ถูกข้าม, วันที่ตามเวลาท้องถิ่น, retry/backoff, CLI, ฟังก์ชันใน `src/report.py` และหน้าแอป Streamlit (ด้วย `AppTest` บนฐานข้อมูลชั่วคราว)

---

## ข้อจำกัดที่รู้อยู่

- **ราคาเก็บเป็น `REAL` (float)** เหมาะกับการวิเคราะห์ราคาหุ้น แต่ไม่เหมาะกับยอดเงินบัญชี
- **รันครั้งแรกได้ `sma_20` เป็น `NULL` ใน 19 วันแรกของแต่ละ ticker** (ยังไม่มีประวัติพอ) รอบถัดไปจะใช้ประวัติจาก `clean_prices` คำนวณต่อ
- **ราคาเป็นราคาที่ซื้อขายจริง ไม่ปรับปันผล** (`auto_adjust=False`) เพื่อให้ข้อมูลที่เก็บไว้ไม่เปลี่ยนทุกครั้งที่มีปันผล ผลคือ `daily_return` ในวันขึ้นเครื่องหมาย XD จะติดลบประมาณเท่าเงินปันผล (เป็นผลตอบแทนจากราคา ไม่ใช่ total return)
- ถ้ามีช่วงวันที่หายไประหว่างข้อมูลที่เก็บไว้กับ batch ใหม่ `daily_return` ของวันแรกจะเทียบกับราคาปิดล่าสุดที่มี
- `raw_prices` เป็น append-only จึงมีแถวซ้ำเมื่อรันหลายรอบ (ตั้งใจเก็บเป็นประวัติดิบ)
- `data/rejected_rows.csv` ถูกเขียนทับทุกครั้งที่มีแถวเสีย และไม่ถูกลบเมื่อรอบถัดไปไม่มีแถวเสีย
- ถ้า `init_db` ล้ม (เช่น เปิดไฟล์ฐานข้อมูลไม่ได้) จะยังไม่มีบันทึก `FAILED` ใน `etl_run_logs`
- retry/backoff มีสูงสุด 3 ครั้ง (รอ 1s, 2s) ถ้ายังล้ม ticker นั้นจะถูกข้ามและ log ไว้ในรอบนั้น
- บน Streamlit Community Cloud ฐานข้อมูลไม่ถาวร (หายเมื่อแอปรีสตาร์ต) และปุ่ม “ดึงข้อมูลล่าสุด” ใช้ได้กับทุกคนที่เปิดแอป
- รันอัตโนมัติด้วย GitHub Actions (`.github/workflows/etl.yml`) ทุกวันอังคารถึงเสาร์ 06:17 น. เวลาไทย (23:17 UTC จันทร์ถึงศุกร์) กับหุ้น `NVDA AAPL GOOGL ANT SPCX BBL.BK` แล้วเก็บฐานข้อมูลไว้ใน branch `data` (commit เฉพาะรอบที่สำเร็จ) กดรันเองได้จากแท็บ Actions ด้วย Run workflow
- GitHub ปิด scheduled workflow อัตโนมัติถ้า repo public ไม่มี activity 60 วัน ถ้าถูกปิดให้เปิดใหม่ที่แท็บ Actions

---

## แนวทางพัฒนาต่อ

1. เพิ่ม query ใน `sql/analytics.sql` (เช่น cumulative return)
2. ย้ายค่าตั้งต้นไปไฟล์ config / `.env`

---

## หมายเหตุการพัฒนา

โปรเจกต์นี้พัฒนาโดยเจ้าของ repo โดยมี AI ช่วยไกด์และรีวิว บางส่วนเขียนด้วยความช่วยเหลือของ Claude ได้แก่ การคำนวณ indicator จากประวัติที่เก็บไว้ (`history_df`/`_add_indicators`), การทำให้รันที่ไม่ได้ข้อมูลเป็น `FAILED` และ workflow ของ CI, หน้า dashboard Streamlit (`app.py`, `src/report.py`) และเทสต์ของมัน
