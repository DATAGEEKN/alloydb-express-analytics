-- Q5: For JFK flat-fare trips (rate code 2), what is the average total and duration by hour?
-- Selective filter: a small slice of the table.
SELECT extract(hour FROM pickup_at)::int                                   AS hour,
       count(*)                                                            AS trips,
       round(avg(total_amount), 2)                                         AS avg_total,
       round((avg(extract(epoch FROM dropoff_at - pickup_at)) / 60)::numeric, 1) AS avg_minutes
FROM yellow_trips
WHERE rate_code_id = 2
GROUP BY 1
ORDER BY 1;
