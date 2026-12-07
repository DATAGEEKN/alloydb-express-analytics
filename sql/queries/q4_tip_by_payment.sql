-- Q4: What is the average tip percentage by payment type?
SELECT payment_type,
       count(*)                                                AS trips,
       round(avg(tip_amount / nullif(fare_amount, 0)) * 100, 2) AS avg_tip_pct
FROM yellow_trips
WHERE fare_amount > 0
GROUP BY payment_type
ORDER BY trips DESC;
