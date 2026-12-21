-- Q2. Net GMV by city since launch (refund counted against its parent order), ranked
SELECT RANK() OVER (ORDER BY SUM(gmv-refund_gmv) DESC) AS rank, city,
       ROUND(SUM(gmv),2) AS gmv, ROUND(SUM(refund_gmv),2) AS refunds, ROUND(SUM(gmv-refund_gmv),2) AS net_gmv
FROM fct_orders WHERE since_launch=1 GROUP BY city ORDER BY rank;
