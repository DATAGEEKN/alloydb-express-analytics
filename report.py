#!/usr/bin/env python3
"""Compare two bench.py runs and write results/report.md.

Usage:
    python report.py                                   # rowstore vs columnar
    python report.py --baseline rowstore --compare columnar
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(path: Path) -> dict[str, dict]:
    with open(path, newline="") as f:
        return {r["query"]: r for r in csv.DictReader(f)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--baseline", default="rowstore")
    p.add_argument("--compare", default="columnar")
    p.add_argument("--results", type=Path, default=ROOT / "results")
    args = p.parse_args()

    base_csv = args.results / f"{args.baseline}.csv"
    comp_csv = args.results / f"{args.compare}.csv"
    for f in (base_csv, comp_csv):
        if not f.exists():
            sys.exit(f"missing {f} - run bench.py --label {f.stem} first")
    base, comp = load(base_csv), load(comp_csv)

    lines = [
        f"| Query | {args.baseline} (ms) | {args.compare} (ms) | Speedup | Columnar scan used |",
        "|---|---:|---:|---:|:---:|",
    ]
    for q, b in base.items():
        if q not in comp:
            continue
        c = comp[q]
        b_ms, c_ms = float(b["median_ms"]), float(c["median_ms"])
        speedup = f"{b_ms / c_ms:.1f}×" if c_ms else "n/a"
        used = "yes" if c["columnar_scan"] == "True" else "no"
        lines.append(f"| {q} | {b_ms:,.1f} | {c_ms:,.1f} | {speedup} | {used} |")

    table = "\n".join(lines)
    note = ("\nMedian server-side execution time from `EXPLAIN (ANALYZE, TIMING OFF)`, "
            f"{base[next(iter(base))]['runs']} runs per query after warm-up.\n")
    out = args.results / "report.md"
    out.write_text(table + "\n" + note)
    print(table)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
