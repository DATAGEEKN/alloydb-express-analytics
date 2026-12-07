| Query | rowstore (ms) | columnar (ms) | Speedup | Columnar scan used |
|---|---:|---:|---:|:---:|
| q1_daily_revenue | 2,123.7 | 3,612.5 | 0.6× | yes |
| q2_hourly_demand | 3,288.6 | 5,241.8 | 0.6× | yes |
| q3_top_zones | 2,831.4 | 3,864.0 | 0.7× | yes |
| q4_tip_by_payment | 2,593.9 | 2,946.4 | 0.9× | yes |
| q5_jfk_flat_fare | 402.8 | 117.4 | 3.4× | yes |
| q6_rolling_7day | 1,282.7 | 1,433.9 | 0.9× | yes |

Median server-side execution time from `EXPLAIN (ANALYZE, TIMING OFF)`, 5 runs per query after warm-up.
