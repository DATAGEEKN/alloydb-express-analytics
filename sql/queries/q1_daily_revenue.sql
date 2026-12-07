-- Q1: How many trips and how much revenue per day?
SELECT date_trunc('day', pickup_at)::date AS day,
       count(*)                           AS trips,
       sum(total_amount)                  AS revenue
FROM yellow_trips
GROUP BY 1
ORDER BY 1;
