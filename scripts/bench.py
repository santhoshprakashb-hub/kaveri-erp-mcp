"""Time each tool as the server runs it (tenant transaction + query + audit write).

    python scripts/bench.py --runs 50

Prints p50 and p95 per tool in milliseconds, measured in this process,
so the numbers exclude MCP transport and model time.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kaveri_mcp import tools  # noqa: E402
from kaveri_mcp.tools import Tenant  # noqa: E402


def p95(values: list[float]) -> float:
    return statistics.quantiles(values, n=20)[-1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", default=os.environ.get("KAVERI_DSN", "postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri"))
    parser.add_argument("--key", default="kaveri-dev-kce")
    parser.add_argument("--runs", type=int, default=50)
    args = parser.parse_args()

    conn = psycopg.connect(args.dsn, autocommit=True)
    t = Tenant.from_api_key(conn, args.key)
    roll = tools.search_students(t, limit=1)["rows"][0]["roll_no"]
    cases = {
        "whoami": lambda: tools.whoami(t),
        "search_students (name)": lambda: tools.search_students(t, query="kumar", limit=25),
        "attendance_below (75%, CSE)": lambda: tools.attendance_below(t, 75, "CSE"),
        "attendance_below (75%, all)": lambda: tools.attendance_below(t, 75, limit=200),
        "fee_dues (all)": lambda: tools.fee_dues(t, limit=200),
        "exam_results": lambda: tools.exam_results(t, roll),
    }
    print(f"{'tool':32} {'p50 ms':>8} {'p95 ms':>8}")
    for name, fn in cases.items():
        fn()  # warm up
        times = []
        for _ in range(args.runs):
            start = time.perf_counter()
            fn()
            times.append((time.perf_counter() - start) * 1000)
        print(f"{name:32} {statistics.median(times):8.1f} {p95(times):8.1f}")


if __name__ == "__main__":
    main()
