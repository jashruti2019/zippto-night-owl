-- Q4. Average order value (GMV) night vs day since launch
SELECT CASE is_night WHEN 1 THEN 'Night' ELSE 'Day' END AS period, COUNT(*) AS orders, ROUND(AVG(gmv),2) AS aov
FROM fct_orders WHERE since_launch=1 GROUP BY is_night ORDER BY is_night DESC;
