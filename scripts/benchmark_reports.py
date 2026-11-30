"""
Benchmark the read-only report queries (FR8, FR9, FR10, FR10b, FR11) exactly as
written in db/queries.sql, using EXPLAIN (ANALYZE, BUFFERS).

Only these SELECT statements are run: earlier sections of queries.sql modify
data, so the whole file is never executed. The script runs ANALYZE first, then
1 warm-up and RUNS measured executions per query, and writes a Markdown report
with table counts, the plan of the last run, scan types and timings.

Usage (from the repo root, with the backend venv):
    backend/.venv/bin/python scripts/benchmark_reports.py
Writes:
    docs/evidence/benchmark_<commit>.md
"""

import json
import os
import re
import statistics
import subprocess
from datetime import datetime
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
RUNS = 5
REPORTS = ["FR8", "FR9", "FR10", "FR10b", "FR11"]
TABLES = ["provider", "vehicle_type", "service_zone", "parking_area", "rider", "technician",
          "battery", "vehicle", "trip", "battery_swap", "maintenance_ticket", "relocation_task"]


def extract_queries() -> dict[str, tuple[str, str]]:
    """Return {label: (title, sql)} for each report block in queries.sql."""
    text = (ROOT / "db" / "queries.sql").read_text()
    out = {}
    for label in REPORTS:
        m = re.search(rf"^-- {label}: ([^\n]*)\n(.*?;)", text, re.M | re.S)
        if not m:
            raise SystemExit(f"{label} not found in db/queries.sql")
        out[label] = (m.group(1).strip(), m.group(2).strip())
    return out


def walk(node, acc):
    """Collect (node type, relation, index) for every plan node."""
    acc.append((node["Node Type"], node.get("Relation Name"), node.get("Index Name")))
    for child in node.get("Plans", []):
        walk(child, acc)
    return acc


def main() -> None:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    queries = extract_queries()
    lines = []
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        version = conn.execute("SELECT version()").fetchone()[0]
        conn.execute("ANALYZE")
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}

        lines += [
            "# Report query benchmark",
            "",
            f"- Commit: `{commit}`",
            f"- Run at: {datetime.now():%Y-%m-%d %H:%M}",
            f"- Server: {version}",
            "- Method: `ANALYZE;` then, per query, 1 warm-up plus "
            f"{RUNS} runs of `EXPLAIN (ANALYZE, BUFFERS)` on the exact SQL in `db/queries.sql`.",
            "- The date window is as written in the file (`2026-11-01` to `2026-12-03`).",
            "",
            "## Table row counts",
            "",
            "| Table | Rows |",
            "|---|---|",
            *[f"| {t} | {n} |" for t, n in counts.items()],
            "",
            "## Summary",
            "",
            "| Report | Rows returned | Scans used | Planning ms (median) | Execution ms (median) | Execution ms (min–max) |",
            "|---|---|---|---|---|---|",
        ]
        details = []
        for label, (title, sql) in queries.items():
            conn.execute(sql)  # warm-up
            plans, exec_ms, plan_ms = [], [], []
            for _ in range(RUNS):
                res = conn.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql).fetchone()[0]
                doc = res[0] if isinstance(res, list) else json.loads(res)[0]
                plans.append(doc)
                exec_ms.append(doc["Execution Time"])
                plan_ms.append(doc["Planning Time"])
            last = plans[-1]
            nodes = walk(last["Plan"], [])
            scans = sorted({f"{t} on {r}" + (f" using {i}" if i else "")
                            for t, r, i in nodes if "Scan" in t and r})
            rows = last["Plan"]["Actual Rows"]
            lines.append(
                f"| {label} | {rows} | {'<br>'.join(scans)} | {statistics.median(plan_ms):.3f} | "
                f"{statistics.median(exec_ms):.3f} | {min(exec_ms):.3f}–{max(exec_ms):.3f} |")
            text_plan = "\n".join(r[0] for r in conn.execute(
                "EXPLAIN (ANALYZE, BUFFERS) " + sql).fetchall())
            details += [f"### {label}: {title}", "", "```sql", sql, "```", "", "```", text_plan, "```", ""]

    lines += ["", "## Plans (one representative run each)", "", *details]
    out = ROOT / "docs" / "evidence" / f"benchmark_{commit}.md"
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[: lines.index("## Plans (one representative run each)")]))
    print(f"\nwrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
