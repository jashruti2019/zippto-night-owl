-- Q5. On-time % vs the promise made (night promise is 15 min, day promise is 10 min)
SELECT CASE is_night WHEN 1 THEN 'Night' ELSE 'Day' END AS period, MIN(promised_minutes) AS promised_minutes,
       ROUND(100.0*AVG(on_time),2) AS on_time_pct,
       ROUND(100.0*AVG(delivered_minutes<=10),2) AS within_10_min_pct, ROUND(AVG(delivered_minutes),2) AS avg_minutes
FROM fct_orders WHERE since_launch=1 GROUP BY is_night ORDER BY is_night DESC;
