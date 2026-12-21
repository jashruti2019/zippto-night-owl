-- M2: contribution margin per order, from cost_sheet.json and cost_rider_by_hour.csv.
--   net_revenue  = 22% x (gmv - discount) + delivery_fee
--   variable_cm  = net_revenue - rider cost for that hour - packaging (7)
--   store cost   = 2,300 per night-enabled store per night since launch, INCLUDING nights with no orders

-- Every night-enabled store x every night since launch (16 stores x 56 nights = 896 store-nights).
DROP TABLE IF EXISTS dim_store_night;
CREATE TABLE dim_store_night AS
WITH RECURSIVE d(night) AS (
  SELECT '2026-09-28' UNION ALL
  SELECT date(night,'+1 day') FROM d WHERE night < (SELECT MAX(order_date) FROM fct_orders))
SELECT s.store_id, s.city, d.night, p.night_store_cost AS store_cost,
       0 AS orders
FROM raw_stores s CROSS JOIN d CROSS JOIN cost_params p WHERE s.night_enabled='True';
CREATE UNIQUE INDEX ux_sn ON dim_store_night(store_id, night);
UPDATE dim_store_night SET orders = COALESCE((
  SELECT n FROM (SELECT store_id, order_date, COUNT(*) n FROM fct_orders WHERE is_night=1 GROUP BY 1,2) x
  WHERE x.store_id=dim_store_night.store_id AND x.order_date=dim_store_night.night),0);

DROP TABLE IF EXISTS fct_margin;
CREATE TABLE fct_margin AS
SELECT o.*,
  CASE WHEN o.hour<4 THEN '1 Night 00-04' WHEN o.hour<12 THEN '2 Morning 06-12' WHEN o.hour<17 THEN '3 Afternoon 12-17'
       WHEN o.hour<22 THEN '4 Evening 17-22' ELSE '5 Late 22-24' END AS hour_band,
  p.gross_margin*(o.gmv-o.discount) AS goods_margin,
  p.gross_margin*(o.gmv-o.discount)+o.delivery_fee AS net_revenue,
  r.rider_cost_per_order AS rider_cost, p.packaging_cost AS packaging_cost,
  p.gross_margin*(o.gmv-o.discount)+o.delivery_fee-r.rider_cost_per_order-p.packaging_cost AS variable_cm,
  CASE WHEN o.is_night=1 THEN sn.store_cost/sn.orders ELSE 0 END AS store_cost_alloc
FROM fct_orders o CROSS JOIN cost_params p
JOIN raw_rider_cost r ON r.hour=o.hour
LEFT JOIN dim_store_night sn ON sn.store_id=o.store_id AND sn.night=o.order_date AND o.is_night=1;
CREATE INDEX ix_m ON fct_margin(since_launch,is_night,city);
CREATE INDEX ix_mc ON fct_margin(customer_id);

-- One row per ASSIGNED user, including those who never ordered: the denominator for the experiment.
DROP TABLE IF EXISTS mart_user;
CREATE TABLE mart_user AS
SELECT e.customer_id, e.experiment_group, c.city, c.signup_date,
  SUM(COALESCE(m.since_launch=1 AND m.is_night=1,0)) AS night_orders,
  SUM(CASE WHEN m.since_launch=1 AND m.is_night=1 THEN m.gmv ELSE 0 END) AS night_gmv,
  SUM(CASE WHEN m.since_launch=1 AND m.is_night=1 THEN m.variable_cm ELSE 0 END) AS night_vcm,
  SUM(COALESCE(m.since_launch=1 AND m.is_night=0,0)) AS day_orders,
  SUM(CASE WHEN m.since_launch=1 AND m.is_night=0 THEN m.gmv ELSE 0 END) AS day_gmv,
  SUM(CASE WHEN m.since_launch=1 AND m.is_night=0 THEN m.variable_cm ELSE 0 END) AS day_vcm,
  SUM(COALESCE(m.since_launch=0,0)) AS pre_orders,
  SUM(CASE WHEN m.since_launch=0 THEN m.gmv ELSE 0 END) AS pre_gmv
FROM raw_experiment e JOIN raw_customers c USING(customer_id) LEFT JOIN fct_margin m USING(customer_id)
GROUP BY 1,2,3,4;
