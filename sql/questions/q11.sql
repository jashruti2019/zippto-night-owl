-- Q11. Raw rows stamped in UTC (before any cleaning)
SELECT COUNT(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
