-- Q9. Refunded GMV as % of GMV, refund attributed to the period of the ORIGINAL order
SELECT CASE is_night WHEN 1 THEN 'Night' ELSE 'Day' END AS period, ROUND(SUM(refund_gmv),2) AS refunded_gmv,
       ROUND(SUM(gmv),2) AS gmv, ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2) AS refund_rate_pct
FROM fct_orders WHERE since_launch=1 GROUP BY is_night ORDER BY is_night DESC;
