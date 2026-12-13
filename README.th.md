# financial-etl-pipeline

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://financial-etl-pipeline.streamlit.app/)

**ภาษา:** [English](README.md) | **ภาษาไทย**

ETL pipeline ขนาดเล็กที่ทำขึ้นเพื่อฝึก data engineering: ดึงราคาหุ้นรายวันจาก `yfinance` แยกแถวเสียออก คำนวณ `daily_return` และ `sma_20` แล้วโหลดลง SQLite แบบรันซ้ำได้โดยข้อมูลไม่ซ้ำ ทุกรอบที่รันมีบันทึกผลไว้

**รันเองอัตโนมัติทุกวันทำการ** บน GitHub Actions และเก็บฐานข้อมูลไว้ใน branch `data` โปรเจกต์นี้เป็นงานด้านข้อมูล ไม่ใช่กลยุทธ์เทรด ไม่มีส่วนไหนทำนายราคา

---

## สถานะจริง (อ่านก่อน)

| ด้าน | สถานะ |
| :--- | :--- |
| ขั้น | ใช้งานได้ครบตั้งแต่ต้นจนจบ รันตามเวลาบน GitHub Actions ผ่าน 3 จาก 3 รอบ (3–5 ธ.ค. 2026) |
| ข้อมูลที่มี | 650 แถวสะอาด จาก 6 หุ้น (`NVDA AAPL GOOGL ANT SPCX BBL.BK`) ช่วง 2 มิ.ย. – 4 ธ.ค. 2026 อยู่ใน branch `data` |
| คุณภาพข้อมูล | ทุกรอบบันทึกลง `etl_run_logs` ว่าดึงได้ / โหลดได้ / ถูกตัดทิ้งกี่แถว และสถานะ `SUCCESS` หรือ `FAILED` แถวเสียไปอยู่ที่ `data/rejected_rows.csv` พร้อมเหตุผล |
| เทสต์ | 31 tests ผ่านทั้งหมด ไม่ต้องต่อเน็ต CI รัน `ruff` + `pytest` บน Ubuntu, Python 3.12 |
| ขนาด | Python ~900 บรรทัด (`main.py`, `app.py`, `src/`) + เทสต์ ~570 บรรทัด |
| ผู้เขียนโค้ด | เจ้าของ repo เขียนเองเพื่อฝึก โดยมี AI (Claude) ช่วยไกด์และรีวิว บางส่วนเขียนด้วยความช่วยเหลือของ Claude (ดูหมายเหตุการพัฒนา) |
| เดโม | Streamlit Community Cloud (ปุ่มด้านบน) ไม่ต้องใช้ API key |

---

## ทำงานอย่างไร

```mermaid
flowchart LR
    YF(["yfinance"]) --> E["extract<br/>ดึง OHLCV รายตัว, retry + backoff"]
    E --> T["transform<br/>กฎ reject 6 แบบ, daily_return, sma_20"]
    T -->|แถวเสีย + เหตุผล| R["data/rejected_rows.csv"]
    T --> L["load<br/>upsert ใน transaction เดียว"]
    L --> DB[("SQLite<br/>raw_prices · clean_prices · etl_run_logs")]
    DB --> APP["Streamlit dashboard"]
    DB --> SQL["sql/analytics.sql"]
    GH["GitHub Actions<br/>จ.–ศ. 23:17 UTC"] -.-> E
    DB -.->|commit เมื่อรันสำเร็จ| DATA["branch: data"]
```

| ขั้น | ไฟล์ | ทำอะไร |
| :--- | :--- | :--- |
| Extract | `src/extract.py` | ดึง OHLCV ทีละตัวด้วย `auto_adjust=False` แปลงวันที่เป็น `YYYY-MM-DD` ตามเวลาท้องถิ่นของตลาด (ไม่เลื่อนเป็น UTC) ลองสูงสุด 3 ครั้งต่อตัว ถ้ายังพังจะข้ามตัวนั้นและ log ไว้ ไม่ทำให้ทั้งรอบล่ม |
| Transform | `src/transform.py` | แยกแถวเสีย 6 แบบ (`null_value`, `non_positive_price`, `high_lt_low`, `ohlc_inconsistent`, `negative_volume`, `duplicate_key`) แล้วคำนวณ `daily_return` และ `sma_20` แยกต่อ ticker โดยใช้ประวัติที่มีอยู่แล้วใน `clean_prices` |
| Load | `src/load.py` | `raw_prices` (เก็บดิบแบบ append), `clean_prices` (`PRIMARY KEY (ticker, trade_date)`, upsert, `CHECK (close > 0 AND high >= low)`, ไม่เขียน `NULL` ทับค่า indicator เดิม), `etl_run_logs` |
| Orchestrator | `main.py` | รัน extract → transform → load โดยเขียนข้อมูลและ log ใน transaction เดียว ถ้าพังหรือไม่ได้ข้อมูลเลยสักตัวจะบันทึก `FAILED` แล้ว raise ต่อ |
| Report | `src/report.py` | ฟังก์ชันอ่านอย่างเดียวสำหรับหน้าแอป |
| Dashboard | `app.py` | Streamlit ธีมเบอร์กันดี มีสวิตช์โหมดมืด: แสดงฐานข้อมูลของ scheduled run จาก branch `data` (อ่านอย่างเดียว โหลดใหม่ทุกชั่วโมง พร้อมเวลาข้อมูลล่าสุด), เลือกหุ้น, ปุ่มรัน pipeline ที่เขียนลงฐานข้อมูลทดลองแยกต่างหาก, สรุปรอบล่าสุด, กราฟ, ราคาล่าสุด, ประวัติการรัน, แถวที่ถูกตัดทิ้ง |

---

## รันอัตโนมัติ (GitHub Actions)

`.github/workflows/etl.yml` รัน **จันทร์ถึงศุกร์ 23:17 UTC (อังคารถึงเสาร์ 06:17 น. เวลาไทย)** ด้วย `--period 5d` กับหุ้น `NVDA AAPL GOOGL ANT SPCX BBL.BK`

1. ดึงฐานข้อมูลกลับมาจาก branch `data`
2. รัน `main.py`
3. force-push ฐานข้อมูลเข้า `data` เป็น commit snapshot เดียว เฉพาะรอบที่สำเร็จและมีข้อมูลเปลี่ยน
4. เขียนสรุปจากแถวล่าสุดของ `etl_run_logs` และเก็บ `logs/etl.log` กับฐานข้อมูลเป็น artifact 7 วัน

กดรันเองได้ที่ **Actions → Scheduled ETL → Run workflow** ใส่หุ้นและช่วงเวลาเองได้ ในทางปฏิบัติ GitHub ปล่อยรันตามเวลาช้ากว่าที่ตั้งไว้ (สัปดาห์แรกช้า 5–23 ชั่วโมง) ข้อมูลยังมาครบ แค่มาช้า

### ทำไมฐานข้อมูลถึงอยู่บน branch `data`

- ฟรีและไม่ต้องดูแล เหมาะกับ pipeline ตัวอย่างขนาดเล็ก (~6 หุ้น ฐานข้อมูลไม่กี่ร้อย KB)
- ทุกรอบจะแทนที่ branch ด้วย orphan commit เดียวที่มีแค่ `financial_etl.db` (force-push ด้วย `--force-with-lease`) history ของ git จึงไม่โตขึ้นจากไฟล์ binary ชุดใหม่ทุกวัน ข้อมูลย้อนหลังทั้งหมดอยู่ในตัวฐานข้อมูลอยู่แล้ว
- artifact 7 วันของ Actions (`etl-log-<run_id>`) คือ backup แบบหมุนเวียน ถ้ารอบไหนดันข้อมูลเสียขึ้นไป
- มีคนเขียนได้ทีละรอบเดียว ผ่าน `concurrency: scheduled-etl` ของ workflow
- ข้อจำกัด: ไม่มี history ย้อนหลังเกิน 7 วัน และ git branch ไม่ใช่ database server ถ้ามีหลายตัวเขียนหรือหลาย service หรือฐานข้อมูลโตถึงหลายสิบ MB ควรย้ายไปใช้ฐานข้อมูล SQLite-compatible แบบ hosted เช่น Turso

---

## เริ่มใช้งาน

ทดสอบกับ Python 3.12

```powershell
python -m pip install -r requirements.txt

python main.py                                   # ค่าเริ่มต้น: AAPL MSFT BBL.BK INVALID123, 1 เดือน
python main.py --tickers AAPL TSLA --period 5d   # ระบุหุ้นและช่วงเวลาเอง
python -m streamlit run app.py                   # dashboard ที่ http://localhost:8501
```

`--period` ใช้ค่าตาม `yfinance` เช่น `5d`, `1mo`, `6mo`, `1y` ส่วน `INVALID123` ในค่าเริ่มต้นตั้งใจใส่ไว้ให้ดึงไม่ได้ เพื่อแสดงว่า ticker ที่พังจะถูกข้าม หน้า dashboard จะโหลด `financial_etl.db` จาก branch `data` แล้ว cache ไว้ 1 ชั่วโมง ปุ่มดึงข้อมูลในแอปเขียนลงฐานข้อมูลทดลองเท่านั้น (`data/trial_etl.db` มีป้ายบอกว่าเป็นข้อมูลทดลอง) ถ้าโหลดจาก branch `data` ไม่สำเร็จ จะแสดงคำเตือนแล้ว fallback ไปดึง AAPL, MSFT, BBL.BK ย้อนหลัง 3 เดือนลงฐานข้อมูลทดลอง เลือกหุ้นได้สูงสุด 8 ตัว ตัวแปรที่ตั้งได้: `ETL_DATA_DB_URL`, `ETL_SCHEDULED_DB_PATH`, `ETL_TRIAL_DB_PATH`

ไฟล์ที่ได้: `data/financial_etl.db`, `data/rejected_rows.csv` (เขียนเฉพาะรอบที่มีแถวเสีย), `logs/etl.log`

### Query วิเคราะห์ข้อมูล

`sql/analytics.sql` มี 6 query:

| # | Query | SQL ที่ใช้ |
| :---: | :--- | :--- |
| 1 | ราคาล่าสุดของแต่ละหุ้น | correlated subquery |
| 2 | ราคาปิดและปริมาณซื้อขายเฉลี่ยต่อหุ้น | `GROUP BY` |
| 3 | 3 วันที่ผลตอบแทนสูงสุดของแต่ละหุ้น | `ROW_NUMBER()` |
| 4 | ประวัติการรัน ETL 10 รอบล่าสุด | `ORDER BY ... LIMIT` |
| 5 | Max drawdown และ drawdown ปัจจุบัน | `MAX() OVER (... ROWS BETWEEN ...)`, self-join |
| 6 | สรุปคุณภาพข้อมูลรายวัน (วันที่เวลาไทย) | `date(..., '+7 hours')`, `NULLIF` |

รันทั้งไฟล์:

```powershell
python -c "import sqlite3,pandas as pd; c=sqlite3.connect('data/financial_etl.db'); [print(pd.read_sql(s,c),'\n') for s in open('sql/analytics.sql',encoding='utf-8').read().split(';') if s.strip()]"
```

---

## เทสต์และ CI

```powershell
python -m pytest -q          # 31 tests ไม่ต้องต่อเน็ต
python -m ruff check .       # lint (กฎ E4, E7, E9, F, I ใน ruff.toml)
```

`.github/workflows/ci.yml` รันทั้งสองคำสั่งทุกครั้งที่ push เข้า `main` และทุก pull request เทสต์ครอบคลุม: กฎ reject, `daily_return` แยกต่อ ticker, upsert และการรันซ้ำ, CHECK constraint, run log, indicator ไม่หายเมื่อรันซ้ำช่วงทับกัน, `FAILED` เมื่อไม่ได้ข้อมูล, การข้าม ticker ที่พัง, วันที่ตามเวลาท้องถิ่น, retry/backoff, ราคาไม่ปรับปันผล, CLI, `src/report.py` และหน้าแอป Streamlit (ด้วย `AppTest` บนฐานข้อมูลชั่วคราว)

---

## ข้อจำกัด

- **ราคาเก็บเป็น `REAL` (float)** เหมาะกับการวิเคราะห์ราคา แต่ไม่เหมาะกับยอดเงินในบัญชี
- **ราคาไม่ปรับปันผล** (`auto_adjust=False`) ข้อมูลที่เก็บไว้จึงไม่เปลี่ยนหลังมีปันผล ผลคือวันขึ้นเครื่องหมาย XD `daily_return` จะติดลบประมาณเท่าเงินปันผล (เป็นผลตอบแทนจากราคา ไม่ใช่ total return)
- **`sma_20` เป็น `NULL` ใน 19 วันแรก** ของแต่ละหุ้น รอบถัดไปจะคำนวณต่อจากประวัติที่เก็บไว้
- ถ้ามีช่วงวันที่หายไประหว่างข้อมูลเดิมกับ batch ใหม่ `daily_return` วันแรกจะเทียบกับราคาปิดล่าสุดที่มี
- `raw_prices` เป็น append-only รันซ้ำจะมีแถวดิบซ้ำ (ตั้งใจเก็บเป็นประวัติ)
- `data/rejected_rows.csv` ถูกเขียนทับเมื่อมีแถวเสีย และไม่ถูกล้างเมื่อรอบถัดไปไม่มีแถวเสีย
- ถ้า `init_db` ล้มเอง (เช่น เปิดไฟล์ฐานข้อมูลไม่ได้) จะไม่มีบันทึก `FAILED`
- บน Streamlit Community Cloud ฐานข้อมูลทดลองไม่ถาวร และใครเปิดแอปก็กดปุ่มดึงข้อมูลได้ (ไม่แตะข้อมูลของ scheduled run)
- GitHub ปิด scheduled workflow ของ repo public ที่ไม่มี activity 60 วัน ถ้าถูกปิดให้เปิดใหม่ที่แท็บ Actions

## โครงสร้างไฟล์

```
main.py              orchestrator + CLI (--tickers, --period)
app.py               Streamlit dashboard
src/
  extract.py         ดึงข้อมูลจาก yfinance, retry + backoff
  transform.py       กฎ reject, daily_return, sma_20
  load.py            schema SQLite, upsert, run log
  report.py          query อ่านอย่างเดียวสำหรับ dashboard
sql/analytics.sql    query วิเคราะห์ 6 ข้อ
tests/               31 pytest tests
.github/workflows/   ci.yml (lint + test), etl.yml (รันตามเวลา)
run_etl.bat          รัน main.py จาก .venv บน Windows (สำหรับ Task Scheduler)
```

## แผนต่อไป

1. แจ้งเตือนเมื่อรันล้ม: ทดสอบว่ารันที่ทุก ticker ดึงไม่ได้จะขึ้นสีแดงใน Actions และส่งอีเมล
2. ย้ายค่าตั้งต้นไปไฟล์ config / `.env`

## หมายเหตุการพัฒนา

เจ้าของ repo เขียนโปรเจกต์นี้เอง โดยมี AI ช่วยไกด์และรีวิว ส่วนที่เขียนด้วยความช่วยเหลือของ Claude ได้แก่ การคำนวณ indicator จากประวัติที่เก็บไว้ (`history_df` / `_add_indicators`), การทำให้รันที่ไม่ได้ข้อมูลเป็น `FAILED`, workflow ของ CI, หน้า dashboard Streamlit (`app.py`, `src/report.py`) และเทสต์ของมัน
