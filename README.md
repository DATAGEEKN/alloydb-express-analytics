# How do I run fast analytical queries on PostgreSQL without a data warehouse?

A benchmark of the **AlloyDB columnar engine** on **AlloyDB Express**, using one month of NYC yellow taxi trips (2.9 million rows). Each query runs with columnar scan on and off in the same session, timed on the server.

**Result:** the columnar engine made a selective filter **4.6× faster** and plain-column aggregations **2.7× faster**, but made queries that group on a calculated value, join or aggregate a calculation **slower (0.5–0.9×)**. It only pays off when the filtering or aggregation happens inside the columnar scan. Storing the derived value as a generated column turned the slowest query from 3,609 ms into 529 ms.

```
NYC TLC parquet ──DuckDB (clean)──► CSV ──COPY──► AlloyDB Express ──► bench.py / ab_test.py ──► results/
```

## Results

Server-side medians of 5 interleaved runs per mode, AlloyDB Express (1 vCPU, PostgreSQL 18.4), 7 December 2026.

| Query | Row store (ms) | Columnar (ms) | Speed-up | Inside the columnar scan |
|---|---:|---:|---:|---|
| q5 JFK flat fare (selective filter) | 443 | 96 | **4.6×** | Filter removed 2,830,294 of 2,926,958 rows |
| q0 `GROUP BY payment_type` (control) | 1,434 | 527 | **2.7×** | Aggregation |
| q1b daily revenue, stored date column | 1,447 | 529 | **2.7×** | Aggregation |
| q4 tip % by payment (calculation in `avg()`) | 2,732 | 3,176 | 0.86× | Filter only |
| q3 top zones (join) | 2,926 | 3,503 | 0.84× | Nothing |
| q6 rolling 7-day (window over `::date`) | 1,080 | 1,463 | 0.74× | Nothing |
| q1 daily revenue, `date_trunc()` | 2,166 | 3,609 | 0.60× | Nothing |
| q2 hourly demand, `extract()` | 2,886 | 5,478 | 0.53× | Nothing |

Check your own queries: in `EXPLAIN ANALYZE`, look for `Rows Aggregated by Columnar Scan` or `Rows Removed by Columnar Filter`. If neither appears, the columnar engine is probably costing you time.

## What's in the repo

| File | What it does |
|---|---|
| `load.py` | Downloads one month of yellow taxi trips plus the zone lookup, cleans in DuckDB, loads with `COPY`, runs `ANALYZE` |
| `sql/schema.sql` | `yellow_trips` (fact) and `taxi_zones` (dimension). No indexes on purpose |
| `sql/queries/*.sql` | The benchmark queries, including `q1b`, which groups on a stored generated date column |
| `sql/columnar.sql` | Estimates, adds and verifies the columns in the column store |
| `bench.py` | Times each query (1 warm-up + 5 runs) from `EXPLAIN (ANALYZE, TIMING OFF)` and saves plans to `results/plans/` |
| `report.py` | Compares two `bench.py` runs in `results/report.md` |
| `ab_test.py` | Runs each query with columnar scan on and off, interleaved in one session, and saves `results/ab_<mode>.json` |

Cleaning rules in `load.py`: pickup inside the month, dropoff not before pickup, 0–500 miles, fare ≥ 0, 0 ≤ total < 10,000. January 2024: 2,964,624 rows read, 37,666 dropped (1.3%), 316 MB on disk.

## Express facts that shape this design

- **The columnar engine is off by default** on a new Express instance (`google_columnar_engine.enabled = off`). Turning it on is a database flag and restarts the instance. Once on, the column store has 400 MB and auto-columnarization is off, so nothing is columnar until you add it.
- Columns added with `google_columnar_engine_add` **don't persist across instance restarts**. `bench.py` prints the column store status at the start of each run.
- `--cpu-count=1` at creation, public DNS endpoint with an IP allowlist.
- Supported regions include europe-west2, used here.

## Steps (Cloud Shell)

### 1. Variables that survive Cloud Shell resets

Cloud Shell clears shell variables when the session resets, so keep them in a file loaded from `.bashrc`. The password command meets the complexity rules.

```bash
DB_PW="Tx9#$(openssl rand -hex 12)Q"
cat > ~/express.env <<EOF
export PROJECT_ID=your-project-id
export REGION=europe-west2
export CLUSTER_ID=taxi-express
export INSTANCE_ID=taxi-primary
export DB_PASSWORD='$DB_PW'
EOF
chmod 600 ~/express.env
grep -q 'source ~/express.env' ~/.bashrc || echo 'source ~/express.env' >> ~/.bashrc
source ~/express.env
gcloud config set project $PROJECT_ID
gcloud services enable alloydb.googleapis.com
gcloud billing projects describe $PROJECT_ID --format="value(billingEnabled)"   # expect True
```

### 2. Create the cluster and instance

```bash
gcloud beta alloydb clusters create $CLUSTER_ID \
    --region=$REGION --password=$DB_PASSWORD --enable-express --project=$PROJECT_ID

time gcloud beta alloydb instances create $INSTANCE_ID \
    --cluster=$CLUSTER_ID --region=$REGION --instance-type=PRIMARY \
    --cpu-count=1 --enable-public-dns --project=$PROJECT_ID
```

Server-side creation time, using the operation ID gcloud printed (0.73 s in this run):

```bash
gcloud alloydb operations describe <OPERATION_ID> --region=$REGION \
    --format="value(metadata.createTime, metadata.endTime)"
```

### 3. Allow your IP and save the connection string

The public endpoint rejects every client until its IP is on the allowlist. Each update replaces the whole list and took about 3 minutes. Cloud Shell gets a new IP after a session reset, so keep a helper:

```bash
cat >> ~/express.env <<'EOF'
allow_my_ip() {
  local ip; ip=$(curl -s ifconfig.me)
  echo "Allowing $ip ..."
  gcloud alloydb instances update $INSTANCE_ID --cluster=$CLUSTER_ID --region=$REGION \
    --authorized-external-networks=$ip/32 --project=$PROJECT_ID
  while gcloud alloydb operations list --region=$REGION --filter="done!=true" --format="value(name)" | grep -q .; do
    echo "$(date +%T) waiting..."; sleep 20
  done
  echo "done"
}
EOF
source ~/express.env
allow_my_ip
```

The DNS name comes back with a trailing dot, and the password's `#` must be URL-encoded:

```bash
DB_HOST=$(gcloud beta alloydb instances describe $INSTANCE_ID --cluster=$CLUSTER_ID \
    --region=$REGION --format="value(networkInfo.publicDnsName)" --project=$PROJECT_ID)
echo "export DB_HOST=${DB_HOST%.}" >> ~/express.env && source ~/express.env
ENC_PW=$(python3 -c "import urllib.parse,os;print(urllib.parse.quote(os.environ['DB_PASSWORD'],safe=''))")
echo "export DATABASE_URL='postgresql://postgres:$ENC_PW@$DB_HOST:5432/postgres?sslmode=require'" >> ~/express.env
source ~/express.env
psql "$DATABASE_URL" -c "select version();"
```

### 4. Turn on the columnar engine

An instance accepts one operation at a time. If the allowlist update is still running, this fails with `ABORTED: unable to queue the operation`. gcloud also returns before the restart finishes (3 min 10 s here), so wait before checking.

```bash
while gcloud alloydb operations list --region=$REGION --filter="done!=true" --format="value(name)" | grep -q .; do
  echo "$(date +%T) waiting..."; sleep 20
done
gcloud alloydb instances update $INSTANCE_ID --cluster=$CLUSTER_ID --region=$REGION \
    --database-flags=google_columnar_engine.enabled=on --project=$PROJECT_ID
while gcloud alloydb operations list --region=$REGION --filter="done!=true" --format="value(name)" | grep -q .; do
  echo "$(date +%T) restarting..."; sleep 20
done
psql "$DATABASE_URL" -c "SHOW google_columnar_engine.enabled;" -c "SHOW google_columnar_engine.memory_size_in_mb;"
```

Expect `on` and `400`. If psql times out, your Cloud Shell IP changed: run `allow_my_ip`.

### 5. Install and load

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python load.py              # January 2024 by default; --month 2024-03 for another month
```

### 6. Row-store baseline, then add the columns

```bash
python bench.py --label rowstore
psql "$DATABASE_URL" -f sql/columnar.sql
python bench.py --label columnar
python report.py
```

`sql/columnar.sql` should show the estimate under 400 MB and `yellow_trips` as `Usable` in `g_columnar_relations`. Run the columnar benchmark straight away: a restart empties the column store.

### 7. On/off comparison in one session

`google_columnar_engine.enable_columnar_scan` switches columnar scans off for a session without a restart, while the column store stays loaded:

```bash
python ab_test.py           # default parallelism (2 workers launched here)
python ab_test.py --no-parallel
```

Every query should show `off=no`, confirming the switch works.

### 8. The fix: store the derived value as a column

Grouping on `date_trunc()` keeps the aggregation out of the scan. A stored generated column brings it back in:

```bash
psql "$DATABASE_URL" <<'EOF'
SELECT google_columnar_engine_drop(relation => 'yellow_trips');
ALTER TABLE yellow_trips ADD COLUMN pickup_date date GENERATED ALWAYS AS (pickup_at::date) STORED;
ANALYZE yellow_trips;
SELECT google_columnar_engine_add(relation => 'yellow_trips',
  columns => 'pickup_at,pickup_date,dropoff_at,rate_code_id,pickup_zone_id,payment_type,fare_amount,tip_amount,total_amount');
EOF
python ab_test.py
```

The `ALTER TABLE` rewrites the table and the new column takes extra storage. `q1b` then shows `Rows Aggregated by Columnar Scan` in its plan.

### 9. Clean up

Storage is billed while the cluster exists, even when idle:

```bash
gcloud alloydb clusters delete $CLUSTER_ID --region=$REGION --force --project=$PROJECT_ID
```

## Gotchas found while building this

| What happened | Fix |
|---|---|
| Columnar engine is off on a new Express instance; the Express overview page doesn't mention it | Set `google_columnar_engine.enabled=on` (restarts the instance) |
| `ABORTED: unable to queue the operation` | An earlier operation (often the allowlist update) is still running. Wait for `operations list --filter="done!=true"` to be empty |
| An immediate `SHOW` still says `off` after the flag change | gcloud returned before the restart finished. Wait for the operation |
| psql times out after Cloud Shell has been idle | Cloud Shell got a new public IP. Run `allow_my_ip` |
| Connection URL fails to parse | URL-encode the password (`#` starts a URL fragment) |
| Variables empty after a Cloud Shell reset | Keep them in `~/express.env`, sourced from `.bashrc` |
| Back-to-back runs vary by up to 60% | Use medians of several runs, interleave on/off (`ab_test.py`) |

![Speed-up by query: columnar wins only when the scan filters or aggregates](images/columnar_speedup_chart.png)

![Same question, two query shapes: date_trunc() vs a stored generated column](images/columnar_plan_comparison.png)
