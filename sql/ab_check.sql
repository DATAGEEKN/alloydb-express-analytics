\pset pager off
\timing on
SET google_columnar_engine.enable_columnar_scan = on;
\echo '--- ON  | control: GROUP BY plain column'
SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type \g /dev/null
SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type \g /dev/null
\echo '--- ON  | q1: GROUP BY date_trunc'
SELECT date_trunc('day', pickup_at)::date, count(*), sum(total_amount) FROM yellow_trips GROUP BY 1 \g /dev/null
SELECT date_trunc('day', pickup_at)::date, count(*), sum(total_amount) FROM yellow_trips GROUP BY 1 \g /dev/null
SET google_columnar_engine.enable_columnar_scan = off;
\echo '--- OFF | control'
SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type \g /dev/null
SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type \g /dev/null
\echo '--- OFF | q1'
SELECT date_trunc('day', pickup_at)::date, count(*), sum(total_amount) FROM yellow_trips GROUP BY 1 \g /dev/null
SELECT date_trunc('day', pickup_at)::date, count(*), sum(total_amount) FROM yellow_trips GROUP BY 1 \g /dev/null
SET google_columnar_engine.enable_columnar_scan = on;
\timing off
\echo '--- plan: control, columnar ON'
EXPLAIN (ANALYZE, COSTS OFF) SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type;
