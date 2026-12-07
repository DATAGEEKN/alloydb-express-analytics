#!/usr/bin/env python3
"""Download one month of NYC yellow taxi trips, clean it with DuckDB, and COPY it into PostgreSQL.

Usage:
    export DATABASE_URL='postgresql://postgres:PASSWORD@HOST/postgres?sslmode=require'
    python load.py                      # January 2024 (default)
    python load.py --month 2024-03
    python load.py --parquet my.parquet --zones zones.csv   # use local files, skip download
"""
import argparse
import os
import re
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import duckdb
import psycopg

ROOT = Path(__file__).resolve().parent
TRIPS_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{month}.parquet"
ZONES_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
CHUNK = 1 << 20  # 1 MiB


def download(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"  using cached {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  downloading {url}")
    urllib.request.urlretrieve(url, tmp)
    tmp.rename(dest)


def sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def month_bounds(month: str) -> tuple[str, str]:
    year, mon = map(int, month.split("-"))
    start = date(year, mon, 1)
    end = date(year + (mon == 12), mon % 12 + 1, 1)
    return start.isoformat(), end.isoformat()


def clean_to_csv(parquet: Path, out_csv: Path, month: str, limit: int | None) -> tuple[int, int, int]:
    """Apply data-quality rules in DuckDB and write a headerless CSV ready for COPY.

    Returns (rows read, rows passing the rules, rows written)."""
    start, end = month_bounds(month)
    src = f"read_parquet({sql_str(str(parquet))})"
    con = duckdb.connect()
    rows_in = con.execute(f"SELECT count(*) FROM {src}").fetchone()[0]

    clean_select = f"""
            SELECT
                TRY_CAST(VendorID        AS SMALLINT)      AS vendor_id,
                CAST(tpep_pickup_datetime  AS TIMESTAMP)   AS pickup_at,
                CAST(tpep_dropoff_datetime AS TIMESTAMP)   AS dropoff_at,
                TRY_CAST(passenger_count AS SMALLINT)      AS passenger_count,
                CAST(trip_distance       AS DOUBLE)        AS trip_distance,
                TRY_CAST(RatecodeID      AS SMALLINT)      AS rate_code_id,
                TRY_CAST(PULocationID    AS SMALLINT)      AS pickup_zone_id,
                TRY_CAST(DOLocationID    AS SMALLINT)      AS dropoff_zone_id,
                TRY_CAST(payment_type    AS SMALLINT)      AS payment_type,
                TRY_CAST(fare_amount          AS DECIMAL(10,2)) AS fare_amount,
                TRY_CAST(tip_amount           AS DECIMAL(10,2)) AS tip_amount,
                TRY_CAST(tolls_amount         AS DECIMAL(10,2)) AS tolls_amount,
                TRY_CAST(total_amount         AS DECIMAL(10,2)) AS total_amount,
                TRY_CAST(congestion_surcharge AS DECIMAL(10,2)) AS congestion_surcharge,
                TRY_CAST(Airport_fee          AS DECIMAL(10,2)) AS airport_fee
            FROM {src}
            WHERE tpep_pickup_datetime >= TIMESTAMP {sql_str(start)}
              AND tpep_pickup_datetime <  TIMESTAMP {sql_str(end)}
              AND tpep_dropoff_datetime >= tpep_pickup_datetime
              AND trip_distance BETWEEN 0 AND 500
              AND fare_amount  >= 0
              AND total_amount >= 0 AND total_amount < 10000
    """
    rows_clean = con.execute(f"SELECT count(*) FROM ({clean_select})").fetchone()[0]
    limit_sql = f"LIMIT {int(limit)}" if limit else ""
    con.execute(f"COPY ({clean_select} {limit_sql}) TO {sql_str(str(out_csv))} (FORMAT csv, HEADER false)")
    rows_out = min(rows_clean, limit) if limit else rows_clean
    con.close()
    return rows_in, rows_clean, rows_out


def copy_file(cur: psycopg.Cursor, copy_sql: str, path: Path) -> None:
    size = path.stat().st_size
    sent = 0
    with cur.copy(copy_sql) as copy, open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            copy.write(chunk)
            sent += len(chunk)
            print(f"\r  {sent / size:6.1%} of {size / CHUNK:,.1f} MiB", end="", flush=True)
    print()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--month", default="2024-01", help="YYYY-MM of the TLC file (default 2024-01)")
    p.add_argument("--parquet", type=Path, help="local trips parquet (skips download)")
    p.add_argument("--zones", type=Path, help="local taxi_zone_lookup.csv (skips download)")
    p.add_argument("--limit", type=int, help="load only N cleaned rows (for a quick dry run)")
    p.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = p.parse_args()

    if not re.fullmatch(r"\d{4}-\d{2}", args.month):
        sys.exit("--month must look like 2024-01")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("Set DATABASE_URL first (see .env.example)")

    print("1/4 Extract")
    parquet = args.parquet or args.data_dir / f"yellow_tripdata_{args.month}.parquet"
    zones = args.zones or args.data_dir / "taxi_zone_lookup.csv"
    if not args.parquet:
        download(TRIPS_URL.format(month=args.month), parquet)
    if not args.zones:
        download(ZONES_URL, zones)

    print("2/4 Clean (DuckDB)")
    clean_csv = args.data_dir / f"yellow_trips_{args.month}_clean.csv"
    clean_csv.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    rows_in, rows_clean, rows_out = clean_to_csv(parquet, clean_csv, args.month, args.limit)
    dropped = rows_in - rows_clean
    print(f"  read {rows_in:,} rows, kept {rows_clean:,}, dropped {dropped:,} "
          f"({dropped / rows_in:.1%}) in {time.perf_counter() - t0:.1f}s")
    if rows_out < rows_clean:
        print(f"  --limit: loading the first {rows_out:,} clean rows")

    print("3/4 Load (COPY)")
    t0 = time.perf_counter()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute((ROOT / "sql" / "schema.sql").read_text())
        with conn.cursor() as cur:
            copy_file(cur, "COPY yellow_trips FROM STDIN (FORMAT csv)", clean_csv)
            copy_file(cur, "COPY taxi_zones FROM STDIN (FORMAT csv, HEADER true)", zones)
        print(f"  loaded in {time.perf_counter() - t0:.1f}s")

        print("4/4 Analyze")
        conn.execute("ANALYZE yellow_trips")
        conn.execute("ANALYZE taxi_zones")
        n, size = conn.execute(
            "SELECT count(*), pg_size_pretty(pg_total_relation_size('yellow_trips')) FROM yellow_trips"
        ).fetchone()
        print(f"  yellow_trips: {n:,} rows, {size} on disk")
    return 0


if __name__ == "__main__":
    sys.exit(main())
