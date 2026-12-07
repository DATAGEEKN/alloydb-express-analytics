#!/usr/bin/env python3
"""Time every query in sql/queries/ and record whether the columnar engine was used.

Timing is server-side execution time from EXPLAIN (ANALYZE, TIMING OFF), so network
latency between you and the instance doesn't blur the comparison.

Usage:
    python bench.py --label rowstore     # before adding columns to the column store
    python bench.py --label columnar     # after running sql/columnar.sql
"""
import argparse
import csv
import json
import os
import statistics
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent
QUERY_DIR = ROOT / "sql" / "queries"


def plan_json(conn: psycopg.Connection, sql: str) -> list:
    row = conn.execute(f"EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) {sql}").fetchone()
    return json.loads(row[0]) if isinstance(row[0], str) else row[0]


def uses_columnar(plan: list) -> bool:
    return "columnar scan" in json.dumps(plan).lower()


def plan_text(conn: psycopg.Connection, sql: str) -> str:
    """Readable plan for the write-up. COLUMNAR_ENGINE adds 'Columnar Check' reasons on AlloyDB."""
    for opts in ("ANALYZE, COSTS OFF, COLUMNAR_ENGINE", "ANALYZE, COSTS OFF"):
        try:
            rows = conn.execute(f"EXPLAIN ({opts}) {sql}").fetchall()
            return "\n".join(r[0] for r in rows)
        except psycopg.Error:
            continue  # plain PostgreSQL doesn't know COLUMNAR_ENGINE
    return ""


def columnar_status(conn: psycopg.Connection) -> str:
    try:
        rows = conn.execute(
            "SELECT relation_name, status, pg_size_pretty(size) FROM g_columnar_relations"
        ).fetchall()
    except psycopg.Error:
        return "g_columnar_relations not available (not AlloyDB?)"
    if not rows:
        return "column store is empty"
    return "; ".join(f"{r[0]}={r[1]} ({r[2]})" for r in rows)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--label", required=True, help="name for this run, e.g. rowstore or columnar")
    p.add_argument("--runs", type=int, default=5, help="timed runs per query (default 5)")
    p.add_argument("--warmup", type=int, default=1, help="untimed runs per query (default 1)")
    p.add_argument("--out", type=Path, default=ROOT / "results")
    args = p.parse_args()

    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("Set DATABASE_URL first (see .env.example)")

    queries = sorted(QUERY_DIR.glob("*.sql"))
    plans_dir = args.out / "plans" / args.label
    plans_dir.mkdir(parents=True, exist_ok=True)
    results = []

    with psycopg.connect(dsn, autocommit=True) as conn:
        print(f"[{args.label}] column store: {columnar_status(conn)}")
        for path in queries:
            sql = path.read_text().strip().rstrip(";")
            for _ in range(args.warmup):
                plan_json(conn, sql)  # also absorbs the ~5s resume if the instance was paused
            times, columnar = [], False
            for _ in range(args.runs):
                plan = plan_json(conn, sql)
                times.append(plan[0]["Execution Time"])
                columnar = columnar or uses_columnar(plan)
            (plans_dir / f"{path.stem}.txt").write_text(plan_text(conn, sql) + "\n")
            row = {
                "query": path.stem,
                "median_ms": round(statistics.median(times), 1),
                "min_ms": round(min(times), 1),
                "max_ms": round(max(times), 1),
                "runs": args.runs,
                "columnar_scan": columnar,
            }
            results.append(row)
            flag = "columnar" if columnar else "row store"
            print(f"  {row['query']:<22} {row['median_ms']:>10,.1f} ms  ({flag})")

    out_csv = args.out / f"{args.label}.csv"
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    print(f"wrote {out_csv} and plans in {plans_dir}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
