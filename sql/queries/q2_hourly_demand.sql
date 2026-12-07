-- Q2: When is demand highest, by weekday and hour?
SELECT extract(isodow FROM pickup_at)::int AS weekday,
       extract(hour FROM pickup_at)::int   AS hour,
       count(*)                            AS trips,
       round(avg(fare_amount), 2)          AS avg_fare
FROM yellow_trips
GROUP BY 1, 2
ORDER BY 1, 2;
