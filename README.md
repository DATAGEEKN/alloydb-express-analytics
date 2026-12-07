# How do I run fast analytical queries on PostgreSQL without a data warehouse?

Load a month of NYC taxi trips (about 3 million rows) into **AlloyDB Express**, time six typical analytics queries on the normal row store, put the queried columns into the **AlloyDB columnar engine**, then time them again. Everything fits in the Express free tier.

```
NYC TLC parquet ──DuckDB (clean)──► CSV ──COPY──► AlloyDB Express ──► bench.py ──► report.md
                                                  (row store, then column store)
```

## What's in the repo

| File | What it does |
|---|---|
| `load.py` | Downloads one month of yellow taxi trips plus the zone lookup, applies data-quality rules in DuckDB, loads with `COPY`, runs `ANALYZE` |
| `sql/schema.sql` | `yellow_trips` (fact) and `taxi_zones` (dimension). No indexes on purpose |
| `sql/queries/*.sql` | Six queries: daily revenue, hourly demand, top zones (join), tip % by payment type, JFK flat-fare slice (selective filter), 7-day rolling average (window) |
| `sql/columnar.sql` | Estimates, adds and verifies the columns in the column store |
| `bench.py` | Runs each query (1 warm-up + 5 timed), records server-side execution time and whether a columnar scan was used, saves plans |
| `report.py` | Builds the before/after table in `results/report.md` |

Data-quality rules applied in `load.py`: pickup inside the month, dropoff not before pickup, 0–500 miles, fare ≥ 0, 0 ≤ total < 10,000. The script prints how many rows each run drops; that number goes in the post.

## Express facts that shape this design

- Columnar engine is on, but fixed: **400 MB** column store memory, auto-columnarization **off**, advisor **off**. The row-store baseline is genuine, and you add columns yourself.
- Columns added with `google_columnar_engine_add` **don't persist across instance restarts**. Express pauses after 15 minutes idle; `bench.py` prints the column store status at the start of each run so you'll see if it was emptied.
- PostgreSQL 18 only, 1 vCPU / 4 GB at creation, 20 GB storage cap (writes stop at 20 GB), no backups, no Terraform.
- Free tier: 50 compute units + 2 GB storage per billing account per month, first 12 months. Compute is per second and stops while idle; storage is billed even when idle.
- Regions: asia-east1, asia-east2, asia-northeast1, asia-southeast1, australia-southeast1, **europe-west2**, us-west1.

## Steps

### 0. Prerequisites

- A Google Cloud project with billing on, and the `roles/alloydb.admin` (or Owner/Editor) role
- `gcloud` with the beta component (Cloud Shell has it), `psql`, Python 3.10+

```bash
export PROJECT_ID=your-project
export REGION=europe-west2
export CLUSTER_ID=taxi-express
export INSTANCE_ID=taxi-primary
export DB_PASSWORD='choose-a-strong-password'

gcloud config set project $PROJECT_ID
gcloud services enable alloydb.googleapis.com
```

If cluster creation complains about another API, enable the ones listed in the AlloyDB quickstart's "Before you begin".

### 1. Create the Express cluster and instance (seconds)

```bash
gcloud beta alloydb clusters create $CLUSTER_ID \
    --region=$REGION \
    --password=$DB_PASSWORD \
    --enable-express \
    --project=$PROJECT_ID

gcloud beta alloydb instances create $INSTANCE_ID \
    --cluster=$CLUSTER_ID \
    --region=$REGION \
    --instance-type=PRIMARY \
    --cpu-count=1 \
    --enable-public-dns \
    --project=$PROJECT_ID
```

`--cpu-count` must be `1` at creation. Screenshot the operation time for the post.

### 2. Allow your IP and get the hostname

The public DNS endpoint rejects every client until you add it to the authorized external networks. Each update replaces the whole list.

```bash
MY_IP=$(curl -s ifconfig.me)

gcloud alloydb instances update $INSTANCE_ID \
    --cluster=$CLUSTER_ID \
    --region=$REGION \
    --authorized-external-networks=$MY_IP/32 \
    --project=$PROJECT_ID

DB_HOST=$(gcloud beta alloydb instances describe $INSTANCE_ID \
    --cluster=$CLUSTER_ID \
    --region=$REGION \
    --format="value(networkInfo.publicDnsName)" \
    --project=$PROJECT_ID)
echo $DB_HOST
```

### 3. Configure the connection and install dependencies

```bash
cp .env.example .env        # put DB_PASSWORD and DB_HOST into DATABASE_URL
set -a; source .env; set +a
psql "$DATABASE_URL" -c "select version();"

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

If `sslmode=require` is rejected, check the instance's SSL settings in the console before loosening it.

### 4. Load the data

```bash
python load.py              # January 2024 by default; --month 2024-03 for another month
```

Note the "read / kept / dropped" line and the size on disk. A 300k-row test came to 34 MB, so expect roughly 350 MB for a full month, well inside the 2 GB free tier. The upload is about 260 MB of CSV; if your connection is slow, run steps 3–7 from Cloud Shell instead (allow Cloud Shell's IP in step 2).

### 5. Baseline: row store

```bash
python bench.py --label rowstore
```

Every query should say `(row store)`.

### 6. Add the columns to the column store

```bash
psql "$DATABASE_URL" -f sql/columnar.sql
```

Check that the estimate is under 400 MB and that `g_columnar_relations` shows `Usable`.

### 7. Columnar run and report

```bash
python bench.py --label columnar
python report.py
```

`results/report.md` has the before/after table. `results/plans/` has the `EXPLAIN` output for both runs; look for `Custom Scan (columnar scan)` and, on queries that didn't speed up, the `Columnar Check` reason.

### 8. (Optional) Does the column store survive a pause?

Leave the instance idle for 15+ minutes, then run `python bench.py --label after-pause`. The first line shows whether the column store is still populated. Whatever you find is worth a paragraph.

To make the columns come back after a restart, docs show setting the `google_columnar_engine.relations` flag instead of calling the function (the `^:^` prefix changes the flag separator because the column list contains commas):

```bash
gcloud alloydb instances update $INSTANCE_ID \
    --cluster=$CLUSTER_ID \
    --region=$REGION \
    --database-flags=^:^google_columnar_engine.relations='postgres.public.yellow_trips(pickup_at,dropoff_at,rate_code_id,pickup_zone_id,payment_type,fare_amount,tip_amount,total_amount)' \
    --project=$PROJECT_ID
```

Updating flags can restart the instance and replaces existing flags. Untested on Express.

### 9. Clean up

Storage is billed while idle, so delete when you've published:

```bash
gcloud alloydb clusters delete $CLUSTER_ID --region=$REGION --force --project=$PROJECT_ID
```

## Write-up

Title: **How do I run fast analytical queries on PostgreSQL without a data warehouse?**

Use the first ~80 words to answer it: one month of NYC taxi data, AlloyDB Express, columnar engine, the headline speedup. Repeat the product names exactly ("AlloyDB Express", "AlloyDB columnar engine").

1. The problem: analytics on app data without standing up a warehouse
2. Setup: Express in ~2 seconds (screenshot)
3. Load: DuckDB clean + COPY, rows dropped and why
4. Baseline numbers
5. Adding columns to the column store (400 MB budget, auto-columnarization off on Express)
6. Results table from `report.md`, with one `EXPLAIN` excerpt
7. What didn't speed up and the `Columnar Check` reason
8. Gotchas: pause/restart and the column store, 20 GB cap, no backups
9. When to move to BigQuery instead
10. Link to this repo

Publish, post on LinkedIn/X with **#AlloyDBSprint**, then fill in columns N (social URL), O (result URLs) and Q (Completed) in the sprint sheet.
