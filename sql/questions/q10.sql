-- Q10. Duplicate rows removed (second and later rows for an order_id, across every status)
SELECT COUNT(*) AS duplicate_rows_removed FROM stg_orders WHERE dup_rank>1;
