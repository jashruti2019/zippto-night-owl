-- Q7. Contribution margin per night order by city, most negative first
WITH v AS (SELECT city, COUNT(*) n, SUM(variable_cm) vcm FROM fct_margin WHERE since_launch=1 AND is_night=1 GROUP BY 1),
     c AS (SELECT city, SUM(store_cost) cost, COUNT(*) store_nights FROM dim_store_night GROUP BY 1)
SELECT city, n AS night_orders, ROUND(1.0*n/store_nights,1) AS orders_per_store_night,
       ROUND((vcm-cost)/n,2) AS cm_per_night_order, ROUND(vcm-cost,0) AS total_cm
FROM v JOIN c USING(city) ORDER BY cm_per_night_order;
