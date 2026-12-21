-- M1: cleaning. Input: raw_* tables loaded 1:1 from the CSVs (raw_row = file row number).
-- Dialect: SQLite 3.25+ (window functions). Nothing is deleted from raw_orders.

-- 1. City spellings: trim + lower first ("bengaluru " and "hyderabad " carry a trailing space), then map.
DROP TABLE IF EXISTS map_city;
CREATE TABLE map_city (variant TEXT PRIMARY KEY, city TEXT NOT NULL);
INSERT INTO map_city VALUES
 ('bengaluru','Bengaluru'),('bangalore','Bengaluru'),('blr','Bengaluru'),
 ('mumbai','Mumbai'),('bombay','Mumbai'),
 ('gurugram','Gurugram'),('gurgaon','Gurugram'),
 ('hyderabad','Hyderabad'),('hyd','Hyderabad');

-- 2. One clock: legacy_pos rows end in 'Z' (UTC). Add 5h30m. App rows are already IST.
-- 3. Duplicates: the same order_id appears twice, sometimes once per source system with a different
--    timestamp format or city spelling, so an exact-row DISTINCT misses most of them. Keep the first row per id.
DROP TABLE IF EXISTS stg_orders;
CREATE TABLE stg_orders AS
SELECT r.raw_row, r.order_id, r.customer_id, r.store_id, r.rider_id,
       r.city AS city_raw, m.city,
       r.created_at AS created_at_raw,
       CASE WHEN r.created_at LIKE '%Z' THEN 1 ELSE 0 END AS was_utc,
       CASE WHEN r.created_at LIKE '%Z'
            THEN datetime(replace(replace(r.created_at,'T',' '),'Z',''), '+330 minutes')
            ELSE r.created_at END AS created_ist,
       r.source_system, r.status, r.gmv, r.discount, r.delivery_fee, r.promo_code,
       r.promised_minutes, r.delivered_minutes,
       CASE WHEN r.is_test = 'True' THEN 1 ELSE 0 END AS is_test,
       ROW_NUMBER() OVER (PARTITION BY r.order_id ORDER BY r.raw_row) AS dup_rank
FROM raw_orders r LEFT JOIN map_city m ON m.variant = lower(trim(r.city));

-- 4. Refunds: separate rows (order_id = parent || '-R', negative gmv), stamped 6 hours AFTER the order.
--    They must be joined to the parent. Using the refund's own clock moves night refunds into the day.
DROP TABLE IF EXISTS clean_refunds;
CREATE TABLE clean_refunds AS
SELECT substr(order_id, 1, length(order_id)-2) AS order_id, -gmv AS refund_gmv, created_ist AS refunded_ist
FROM stg_orders WHERE status='REFUNDED' AND dup_rank=1 AND is_test=0;
CREATE UNIQUE INDEX ux_ref ON clean_refunds(order_id);

-- 5. Clean fact table: one row per real, delivered order.
DROP TABLE IF EXISTS fct_orders;
CREATE TABLE fct_orders AS
SELECT o.order_id, o.customer_id, o.store_id, o.rider_id, o.city, o.created_ist,
       date(o.created_ist) AS order_date,
       CAST(strftime('%H', o.created_ist) AS INTEGER) AS hour,
       CAST((julianday(date(o.created_ist)) - julianday('2026-08-03')) / 7 AS INTEGER) + 1 AS week,
       CASE WHEN CAST(strftime('%H', o.created_ist) AS INTEGER) < 4 THEN 1 ELSE 0 END AS is_night,
       CASE WHEN o.created_ist >= '2026-09-28 00:00:00' THEN 1 ELSE 0 END AS since_launch,
       o.gmv, o.discount, o.delivery_fee, o.promo_code, COALESCE(f.refund_gmv, 0) AS refund_gmv,
       o.promised_minutes, o.delivered_minutes,
       CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END AS on_time,
       e.experiment_group
FROM stg_orders o
LEFT JOIN clean_refunds f ON f.order_id = o.order_id
LEFT JOIN raw_experiment e ON e.customer_id = o.customer_id
WHERE o.dup_rank=1 AND o.is_test=0 AND o.status='DELIVERED';
CREATE UNIQUE INDEX ux_fct ON fct_orders(order_id);
CREATE INDEX ix_fct ON fct_orders(since_launch, is_night, city);
