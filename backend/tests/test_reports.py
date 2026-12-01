"""
Report-query tests: FR1 (rentable vehicles) and FR11 (relocation decisions)
must use the same definition of "rentable".

The SQL is read from db/queries.sql, so the test checks the submitted queries,
not a copy. The API in backend/app/main.py uses the same available_now rule.

Run from backend/ with the virtual environment active:
    python -m pytest tests/test_reports.py -v
"""

import re
from pathlib import Path

from test_rules import add_battery, add_vehicle

QUERIES = (Path(__file__).resolve().parents[2] / "db" / "queries.sql").read_text()


def query(label: str) -> str:
    m = re.search(rf"^-- {label}: [^\n]*\n(.*?;)", QUERIES, re.S | re.M)
    assert m, f"{label} not found in db/queries.sql"
    return m.group(1)


def test_fr11_counts_only_vehicles_that_fr1_lists(conn, world):
    """Vehicles at rack A: only the first one is rentable."""
    w = world
    cases = [
        (80, "serviceable", "available"),    # rentable
        (14, "serviceable", "available"),    # marked available, battery under 20%
        (90, "charging", "available"),       # battery not serviceable
        (90, "serviceable", "maintenance"),  # vehicle not available
    ]
    vehicles = [add_vehicle(conn, w, w.lime, add_battery(conn, w.lime, charge, bat), status)
                for charge, bat, status in cases]

    fr1 = {r["vehicle_id"] for r in conn.execute(query("FR1")).fetchall()}
    assert fr1 & set(vehicles) == {vehicles[0]}

    fr11 = {r["zone_name"]: r for r in conn.execute(query("FR11")).fetchall()}
    zone_a = conn.execute("SELECT zone_name FROM service_zone WHERE zone_id = %s", (w.zone_a,)).fetchone()["zone_name"]
    assert fr11[zone_a]["current_available_vehicles"] == 1
