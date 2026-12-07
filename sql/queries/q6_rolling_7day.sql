-- Q6: What is the 7-day rolling average of daily trips? (aggregate + window function)
WITH daily AS (
    SELECT pickup_at::date AS day,
           count(*)        AS trips
    FROM yellow_trips
    GROUP BY 1
)
SELECT day,
       trips,
       round(avg(trips) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 0) AS trips_7d_avg
FROM daily
ORDER BY day;
