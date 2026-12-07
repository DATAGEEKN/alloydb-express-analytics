-- Q3: Which pickup zones bring in the most revenue? (join to a small dimension table)
SELECT z.borough,
       z.zone,
       count(*)            AS trips,
       sum(t.total_amount) AS revenue
FROM yellow_trips t
JOIN taxi_zones z ON z.zone_id = t.pickup_zone_id
GROUP BY z.borough, z.zone
ORDER BY revenue DESC
LIMIT 10;
