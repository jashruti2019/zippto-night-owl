-- Q3. Night share of orders since launch
SELECT SUM(is_night) AS night_orders, COUNT(*) AS all_orders, ROUND(100.0*SUM(is_night)/COUNT(*),2) AS night_share_pct
FROM fct_orders WHERE since_launch=1;
