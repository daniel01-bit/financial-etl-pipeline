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

--5) Max drawdown : วัดจากจุดสูงสุดร่สงกี่ % 
WITH peaks AS (
    SELECT ticker, trade_date, close,
        MAX(close) OVER (
            PARTITION BY ticker
            ORDER BY trade_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS running_peak
    FROM clean_prices
),
dd AS (
    SELECT * ,
        close / running_peak - 1.0 AS drawdown,
        ROW_NUMBER() OVER (PARTITION BY ticker
                        ORDER BY close / running_peak - 1.0,
                        trade_date) AS rn_worst,
        ROW_NUMBER() OVER (PARTITION BY ticker
                            ORDER BY trade_date DESC) AS rn_latest
    FROM peaks
)
SELECT w.ticker,
        ROUND(w.drawdown,4) AS max_drawdown,
        w.trade_date        AS max_dd_date,
        ROUND(l.drawdown,4) AS current_drawdown
FROM dd w
JOIN dd l ON l.ticker = w.ticker AND l.rn_latest = 1
WHERE w.rn_worst = 1
ORDER BY w.ticker ;


-- 6) daily : สรุปคุณภาพข้อมูลรายวัน 
SELECT date(run_timestamp, '+7 hours') AS run_date_th,
        COUNT(*)        AS runs,
        SUM(status = 'FAILED') AS faliled_runs,
        SUM(rows_extracted) AS extracted,
        SUM(rows_loaded) AS loaded,
        SUM(rows_rejected) AS rejected,
        ROUND(1.0 * SUM(rows_rejected) / NULLIF(SUM(rows_extracted),0),4) AS reject_rate
FROM etl_run_logs
GROUP BY run_date_th
ORDER BY run_date_th ;
