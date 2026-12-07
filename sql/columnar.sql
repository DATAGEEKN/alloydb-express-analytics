-- Run after the row-store baseline:
--   psql "$DATABASE_URL" -f sql/columnar.sql
--
-- AlloyDB Express ships the columnar engine with fixed settings:
-- 400 MB of column store memory, auto-columnarization off, advisor off.
-- So nothing is columnar until you add it yourself.

\echo '--- 0. Columnar engine settings'
SHOW google_columnar_engine.enabled;
SHOW google_columnar_engine.memory_size_in_mb;

\echo '--- 1. Estimate column store size (must fit in 400 MB)'
SELECT google_columnar_engine_estimate(
    relation => 'yellow_trips',
    columns  => 'pickup_at,dropoff_at,rate_code_id,pickup_zone_id,payment_type,fare_amount,tip_amount,total_amount'
);

\echo '--- 2. Add only the columns the benchmark queries use'
SELECT google_columnar_engine_add(
    relation => 'yellow_trips',
    columns  => 'pickup_at,dropoff_at,rate_code_id,pickup_zone_id,payment_type,fare_amount,tip_amount,total_amount'
);

\echo '--- 3. Verify: status should be Usable'
SELECT relation_name, status, pg_size_pretty(size) AS size
FROM g_columnar_relations;

SELECT column_name, pg_size_pretty(size_in_bytes) AS size
FROM g_columnar_columns
WHERE relation_name = 'yellow_trips'
ORDER BY size_in_bytes DESC;
