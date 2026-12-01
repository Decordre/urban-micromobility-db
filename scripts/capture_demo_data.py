"""
Capture real execution evidence for docs/project_demo.html.

Read-only facts (table counts, sample rows, report results) are read from the
demo database. Data-changing requirements (FR2, FR3, FR5, FR6, FR7) and the
rule rejections are executed for real inside ONE transaction that is rolled
back at the end, so the page shows genuine before/after states while the demo
data stays exactly as it was.

Usage (repo root, backend venv, database running):
    backend/.venv/bin/python scripts/capture_demo_data.py
Writes:
    docs/demo_data.json
"""

import json
import os
import subprocess
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

TABLES = ["provider", "vehicle_type", "service_zone", "parking_area", "rider", "technician",
          "battery", "vehicle", "trip", "battery_swap", "maintenance_ticket", "relocation_task"]

VEHICLE_SQL = """
SELECT v.vehicle_id, p.provider_name, vt.type_name, v.operational_status AS status,
       v.installed_battery_id AS battery_id, b.charge_percentage AS charge,
       COALESCE(pa.name, '(between racks)') AS rack
FROM vehicle v
JOIN provider p USING (provider_id)
JOIN vehicle_type vt USING (type_id)
LEFT JOIN battery b ON b.battery_id = v.installed_battery_id
LEFT JOIN parking_area pa ON pa.center_latitude = v.current_latitude
                         AND pa.center_longitude = v.current_longitude
WHERE v.vehicle_id = %s
"""


def clean(o):
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, datetime):
        return o.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


def rows(conn, sql, params=()):
    return clean(conn.execute(sql, params).fetchall())


def one(conn, sql, params=()):
    return clean(conn.execute(sql, params).fetchone())


def vehicle(conn, vid):
    return one(conn, VEHICLE_SQL, (vid,))


def attempt(conn, label, sql, params=()):
    """Run a statement that should be rejected; record the database's message."""
    try:
        with conn.transaction():
            conn.execute(sql, params)
        return {"label": label, "rejected": False, "message": "ACCEPTED (unexpected)"}
    except psycopg.Error as e:
        return {"label": label, "rejected": True,
                "message": (e.diag.message_primary or str(e)).strip()}


def main() -> None:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    out = {"captured_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": commit}

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        out["server"] = one(conn, "SELECT current_setting('server_version') AS v")["v"]
        out["counts"] = {t: one(conn, f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in TABLES}
        out["fk_count"] = one(conn, "SELECT COUNT(*) AS n FROM pg_constraint "
                                    "WHERE contype = 'f' AND connamespace = 'public'::regnamespace")["n"]
        out["triggers"] = rows(conn, "SELECT DISTINCT event_object_table AS tbl, trigger_name AS name, "
                                     "action_timing AS timing FROM information_schema.triggers ORDER BY 1")
        out["samples"] = {
            "provider": rows(conn, "SELECT * FROM provider ORDER BY 1"),
            "parking_area": rows(conn, "SELECT p.parking_area_id, p.name, z.zone_name FROM parking_area p "
                                       "JOIN service_zone z USING (zone_id) ORDER BY 1"),
            "vehicle": rows(conn, "SELECT v.vehicle_id, p.provider_name, vt.type_name, v.operational_status, "
                                  "v.installed_battery_id, b.charge_percentage FROM vehicle v "
                                  "JOIN provider p USING (provider_id) JOIN vehicle_type vt USING (type_id) "
                                  "LEFT JOIN battery b ON b.battery_id = v.installed_battery_id ORDER BY 1"),
            "trip": rows(conn, "SELECT trip_id, rider_id, vehicle_id, start_parking_area_id AS from_rack, "
                               "end_parking_area_id AS to_rack, start_time, end_time, distance, "
                               "end_battery_charge, trip_status FROM trip ORDER BY trip_id LIMIT 5"),
            "maintenance_ticket": rows(conn, "SELECT ticket_id, vehicle_id, technician_id, priority, status, "
                                             "opening_time, completion_time FROM maintenance_ticket ORDER BY 1"),
        }

        # FR1 and FR4 (read-only), same SQL shape as the API
        out["fr1"] = rows(conn, """
            SELECT v.vehicle_id, p.provider_name, vt.type_name, sz.zone_name, b.charge_percentage
            FROM vehicle v JOIN provider p USING (provider_id) JOIN vehicle_type vt USING (type_id)
            JOIN battery b ON b.battery_id = v.installed_battery_id
            JOIN parking_area pa ON pa.center_latitude = v.current_latitude AND pa.center_longitude = v.current_longitude
            JOIN service_zone sz ON sz.zone_id = pa.zone_id
            WHERE v.operational_status = 'available' AND b.service_status = 'serviceable' AND b.charge_percentage >= 20
            ORDER BY v.vehicle_id""")

        # ---- Data-changing requirements, executed for real, then rolled back ----
        live = {}
        # FR2: start a trip
        before = vehicle(conn, 4)
        trip = one(conn, "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, "
                         "start_longitude, start_time, trip_status) VALUES (2, 4, 1, 33.752800, -84.386100, "
                         "date_trunc('minute', NOW()), 'active') RETURNING trip_id, rider_id, vehicle_id, "
                         "start_zone_id, start_time, trip_status")
        live["fr2"] = {"before": before, "row": trip, "after": vehicle(conn, 4),
                       "sql": "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, ..., trip_status)\n"
                              "VALUES (2, 4, 1, ..., 'active');"}
        live["fr2_blocked"] = [
            attempt(conn, "Second rider asks for the same vehicle 4",
                    "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, start_longitude, "
                    "trip_status) VALUES (5, 4, 1, 33.7528, -84.3861, 'active')"),
            attempt(conn, "Rider 2 (already riding) asks for vehicle 5",
                    "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, start_longitude, "
                    "trip_status) VALUES (2, 5, 1, 33.7528, -84.3861, 'active')"),
            attempt(conn, "Rent vehicle 3, whose battery is at 14%",
                    "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, start_longitude, "
                    "trip_status) VALUES (6, 3, 1, 33.7528, -84.3861, 'active')"),
        ]
        # FR3: complete it
        conn.execute("UPDATE trip SET end_parking_area_id = 2, end_time = start_time + INTERVAL '11 minutes', "
                     "distance = 1.10, end_battery_charge = 64, trip_status = 'completed' WHERE trip_id = %s",
                     (trip["trip_id"],))
        live["fr3"] = {"row": one(conn, "SELECT trip_id, end_parking_area_id, end_zone_id, end_time, distance, "
                                        "end_battery_charge, trip_status, ROUND(EXTRACT(EPOCH FROM end_time - "
                                        "start_time) / 60.0, 2) AS duration_minutes FROM trip WHERE trip_id = %s",
                                  (trip["trip_id"],)),
                       "after": vehicle(conn, 4),
                       "sql": "UPDATE trip SET end_parking_area_id = 2, end_time = start_time + '11 min',\n"
                              "  distance = 1.10, end_battery_charge = 64, trip_status = 'completed'\n"
                              f"WHERE trip_id = {trip['trip_id']};"}
        # FR5: battery swap
        before = vehicle(conn, 1)
        live["fr5_blocked"] = [
            attempt(conn, "Bird technician 2 swaps a Lime vehicle's battery",
                    "INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id) "
                    "VALUES (1, 1, 5, 2)"),
            attempt(conn, "Install Bird battery 6 into Lime vehicle 1",
                    "INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id) "
                    "VALUES (1, 1, 6, 1)"),
        ]
        conn.execute("INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id) "
                     "VALUES (1, 1, 5, 1)")
        live["fr5"] = {"before": before, "after": vehicle(conn, 1),
                       "sql": "INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id)\n"
                              "VALUES (1, 1, 5, 1);"}
        # FR6: maintenance lifecycle
        before = vehicle(conn, 7)
        tid = one(conn, "INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, "
                        "status) VALUES (7, 2, 'Bell missing', 'medium', 'in_progress') RETURNING ticket_id")["ticket_id"]
        during = vehicle(conn, 7)
        blocked = attempt(conn, "Rent vehicle 7 while its ticket is open",
                          "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, "
                          "start_longitude, trip_status) VALUES (7, 7, 1, 33.7528, -84.3861, 'active')")
        conn.execute("UPDATE maintenance_ticket SET status = 'closed', completion_time = NOW(), "
                     "resolution_notes = 'Fitted new bell' WHERE ticket_id = %s", (tid,))
        live["fr6"] = {"before": before, "during": during, "blocked": blocked, "after": vehicle(conn, 7),
                       "ticket_id": tid,
                       "sql": "INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status)\n"
                              "VALUES (7, 2, 'Bell missing', 'medium', 'in_progress');\n"
                              f"UPDATE maintenance_ticket SET status = 'closed', completion_time = NOW(),\n"
                              f"  resolution_notes = 'Fitted new bell' WHERE ticket_id = {tid};"}
        # FR7: relocation
        before = vehicle(conn, 10)
        task = one(conn, "INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, "
                         "status) VALUES (10, 2, 3, 4, 'in_progress') RETURNING task_id")["task_id"]
        during = vehicle(conn, 10)
        conn.execute("UPDATE relocation_task SET status = 'completed', completion_time = NOW() WHERE task_id = %s",
                     (task,))
        live["fr7"] = {"before": before, "during": during, "after": vehicle(conn, 10),
                       "sql": "INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status)\n"
                              "VALUES (10, 2, 3, 4, 'in_progress');\n"
                              f"UPDATE relocation_task SET status = 'completed', completion_time = NOW() WHERE task_id = {task};"}
        conn.rollback()
        out["live"] = live

        # proof the rollback left the demo data untouched
        out["after_rollback"] = {t: one(conn, f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in TABLES}
        out["after_rollback_vehicles"] = [vehicle(conn, v) for v in (1, 4, 7, 10)]
        conn.rollback()

    # test and benchmark evidence already saved in docs/evidence
    ev = ROOT / "docs" / "evidence"
    after = next(ev.glob("pytest_after_fix_*.txt"))
    out["tests"] = {
        "file": after.name,
        "names": [line.split("::", 1)[1].split(" PASSED")[0] for line in after.read_text().splitlines()
                  if " PASSED" in line and "::" in line],
        "summary": [line for line in after.read_text().splitlines() if "passed" in line][-1].strip("= "),
    }

    # report endpoints as the running API returns them (FR4, FR8-FR11)
    import urllib.request
    api = {}
    for p in ["/reports/low-battery?threshold=25", "/reports/trip-demand", "/reports/provider-usage",
              "/reports/maintenance-performance", "/reports/relocation-decisions"]:
        with urllib.request.urlopen("http://127.0.0.1:8000" + p, timeout=10) as r:
            api[p] = json.load(r)
    out["api"] = api

    path = ROOT / "docs" / "demo_data.json"
    path.write_text(json.dumps(out, indent=1))
    print(f"wrote {path.relative_to(ROOT)}; counts unchanged after rollback: {out['counts'] == out['after_rollback']}")

    # inline the evidence into the demo page between its DATA markers
    page = ROOT / "docs" / "project_demo.html"
    if page.exists():
        html = page.read_text()
        start, end = "<!--DATA-->", "<!--/DATA-->"
        i, j = html.index(start) + len(start), html.index(end)
        blob = json.dumps(out).replace("</", "<\\/")
        html = html[:i] + f'<script id="evidence" type="application/json">{blob}</script>' + html[j:]
        page.write_text(html)
        print(f"updated {page.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
