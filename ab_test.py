"""Columnar scan ON vs OFF, interleaved in one session, server-side Execution Time.

    python ab_test.py                 # default parallelism
    python ab_test.py --no-parallel   # SET max_parallel_workers_per_gather = 0
"""
import argparse
import json
import os
import statistics
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent
QUERY_DIR = ROOT / "sql" / "queries"
CONTROL = ("q0_control_plain_groupby",
           "SELECT payment_type, count(*), sum(total_amount) FROM yellow_trips GROUP BY payment_type")


def exec_ms(conn, sql):
    row = conn.execute(f"EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) {sql}").fetchone()
    plan = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    return plan[0]["Execution Time"], "columnar scan" in json.dumps(plan).lower()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--no-parallel", action="store_true")
    a = p.parse_args()
    dsn = os.environ.get("DATABASE_URL") or sys.exit("Set DATABASE_URL first")

    queries = [CONTROL] + [(f.stem, f.read_text().strip().rstrip(";"))
                           for f in sorted(QUERY_DIR.glob("*.sql"))]
    label = "serial" if a.no_parallel else "parallel"
    results = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        if a.no_parallel:
            conn.execute("SET max_parallel_workers_per_gather = 0")
        print(f"mode={label} runs={a.runs} (ON/OFF interleaved, server-side Execution Time)")
        for name, sql in queries:
            t = {"on": [], "off": []}
            used = {"on": False, "off": False}
            for s in ("on", "off"):  # warm-up
                conn.execute(f"SET google_columnar_engine.enable_columnar_scan = {s}")
                exec_ms(conn, sql)
            for i in range(a.runs):
                for s in (("on", "off") if i % 2 == 0 else ("off", "on")):
                    conn.execute(f"SET google_columnar_engine.enable_columnar_scan = {s}")
                    ms, col = exec_ms(conn, sql)
                    t[s].append(ms)
                    used[s] = used[s] or col
            on, off = statistics.median(t["on"]), statistics.median(t["off"])
            results.append({"query": name, "off_ms": round(off, 1), "on_ms": round(on, 1),
                            "speedup": round(off / on, 2), "columnar_used_on": used["on"],
                            "columnar_used_off": used["off"], "on_runs": t["on"], "off_runs": t["off"]})
            print(f"  {name:<26} off {off:9,.1f}  on {on:9,.1f} ms  {off / on:4.1f}x  "
                  f"columnar on={'yes' if used['on'] else 'no'} off={'yes' if used['off'] else 'no'}  "
                  f"spread off {min(t['off']):,.0f}-{max(t['off']):,.0f} on {min(t['on']):,.0f}-{max(t['on']):,.0f}")
        conn.execute("SET google_columnar_engine.enable_columnar_scan = on")

    out = ROOT / "results" / f"ab_{label}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
