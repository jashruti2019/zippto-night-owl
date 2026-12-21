-- Q6. Contribution margin per order since launch; store cost comes from all store-nights, not from orders
WITH v AS (SELECT is_night, COUNT(*) n, SUM(variable_cm) vcm FROM fct_margin WHERE since_launch=1 GROUP BY 1),
     c AS (SELECT SUM(store_cost) cost FROM dim_store_night)
SELECT CASE is_night WHEN 1 THEN 'Night' ELSE 'Day' END AS period, n AS orders,
       ROUND(vcm/n,2) AS cm_before_store_cost,
       ROUND(CASE is_night WHEN 1 THEN cost/n ELSE 0 END,2) AS store_cost_per_order,
       ROUND((vcm - CASE is_night WHEN 1 THEN cost ELSE 0 END)/n,2) AS cm_per_order,
       ROUND(vcm - CASE is_night WHEN 1 THEN cost ELSE 0 END,0) AS total_cm
FROM v CROSS JOIN c ORDER BY is_night DESC;
