-- Q12. Night orders per ASSIGNED user since launch, and lift
WITH g AS (SELECT experiment_group, COUNT(*) users, SUM(night_orders) night_orders, 1.0*SUM(night_orders)/COUNT(*) per_user
           FROM mart_user GROUP BY 1)
SELECT experiment_group, users, night_orders, ROUND(per_user,4) AS night_orders_per_user,
       ROUND(100.0*(per_user/(SELECT per_user FROM g WHERE experiment_group='control')-1),2) AS lift_vs_control_pct
FROM g ORDER BY experiment_group DESC;
