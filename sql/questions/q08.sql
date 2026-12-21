-- Q8. Night repeat rate: customers with 2+ night orders / customers with 1+
WITH u AS (SELECT customer_id, COUNT(*) n FROM fct_orders WHERE since_launch=1 AND is_night=1 GROUP BY 1)
SELECT COUNT(*) AS night_customers, SUM(n>=2) AS repeat_customers, ROUND(100.0*SUM(n>=2)/COUNT(*),2) AS night_repeat_rate_pct FROM u;
