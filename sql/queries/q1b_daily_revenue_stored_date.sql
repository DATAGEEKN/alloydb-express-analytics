-- Q1b: same as Q1, grouped on a stored generated date column instead of date_trunc()
SELECT pickup_date AS day, count(*) AS trips, sum(total_amount) AS revenue
FROM yellow_trips
GROUP BY 1
ORDER BY 1;
