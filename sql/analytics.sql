-- Analytics queries (SQLite) บนตารางที่ ETL โหลดไว้

-- 1) แถวล่าสุดของแต่ละหุ้น
SELECT c.ticker, c.trade_date, c.close
FROM clean_prices c
WHERE c.trade_date = (
    SELECT MAX(trade_date) FROM clean_prices WHERE ticker = c.ticker
)
ORDER BY c.ticker;

-- 2) สรุปราคาปิดเฉลี่ยและปริมาณซื้อขายเฉลี่ยต่อหุ้น
SELECT ticker, COUNT(*) AS DAYS, ROUND(AVG(close),2) AS avg_close,
    CAST(AVG(volume) AS INTEGER) AS avg_volume
FROM clean_prices
GROUP BY ticker
ORDER BY ticker;

-- 3) 3 วันที่ผลตอบแทนรายวันสูงสุดของแต่ละหุ้น (window function)
SELECT ticker, trade_date, daily_return FROM (
    SELECT ticker, trade_date, daily_return, ROW_NUMBER() OVER (PARTITION BY ticker
ORDER BY daily_return DESC) AS rn
    FROM clean_prices
    WHERE daily_return IS NOT NULL
)
WHERE rn <= 3
ORDER BY ticker, rn;

-- 4) ประวัติการรัน ETL ล่าสุด 10 รอบ
SELECT run_id, run_timestamp, status , rows_extracted, rows_loaded, rows_rejected
FROM etl_run_logs
ORDER BY run_id DESC
LIMIT 10;
