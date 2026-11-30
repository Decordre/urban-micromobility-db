"""
Business-rule tests for the schema and triggers (db/01_schema.sql, db/02_triggers.sql).

Every test builds its own small fleet (see conftest.build_world), runs against
a dedicated test database and is rolled back afterwards. Operations that
should fail run inside a SAVEPOINT; the test then checks that the failure left
no partial trip, battery or fleet change behind.

Run from backend/ with the virtual environment active:
    python -m pytest tests/test_rules.py -v
"""

import threading
import time

import psycopg
import pytest

from conftest import build_world

T0 = "2026-11-16 08:00:00"
T1 = "2026-11-16 08:12:00"
T_BEFORE = "2026-11-16 07:50:00"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def val(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    return None if row is None else next(iter(row.values()))


def add_battery(conn, provider, charge=80, status="serviceable"):
    return val(conn, "INSERT INTO battery (provider_id, charge_percentage, service_status) "
                     "VALUES (%s, %s, %s) RETURNING battery_id", (provider, charge, status))


def add_vehicle(conn, w, provider, battery, status="available"):
    return val(conn, "INSERT INTO vehicle (provider_id, type_id, installed_battery_id, operational_status, "
                     "current_latitude, current_longitude) VALUES (%s, %s, %s, %s, 33.752800, -84.386100) "
                     "RETURNING vehicle_id", (provider, w.scooter, battery, status))


def lime_vehicle(conn, w, charge=80, bat_status="serviceable", status="available"):
    return add_vehicle(conn, w, w.lime, add_battery(conn, w.lime, charge, bat_status), status)


def start_trip(conn, w, rider, vehicle, start=T0, zone=None):
    return val(conn, "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_zone_id, "
                     "start_latitude, start_longitude, start_time, trip_status) "
                     "VALUES (%s, %s, %s, %s, 33.752800, -84.386100, %s, 'active') RETURNING trip_id",
               (rider, vehicle, w.rack_a, zone or w.zone_a, start))


def complete_trip(conn, w, trip, end=T1, rack=None, distance=1.2, charge=70):
    conn.execute("UPDATE trip SET end_parking_area_id = %s, end_time = %s, distance = %s, "
                 "end_battery_charge = %s, trip_status = 'completed' WHERE trip_id = %s",
                 (rack if rack is not None else w.rack_b, end, distance, charge, trip))


def vehicle(conn, vid):
    return conn.execute("SELECT v.operational_status AS status, v.installed_battery_id AS battery, "
                        "v.current_latitude AS lat, v.current_longitude AS lon, b.charge_percentage AS charge "
                        "FROM vehicle v LEFT JOIN battery b ON b.battery_id = v.installed_battery_id "
                        "WHERE v.vehicle_id = %s", (vid,)).fetchone()


def snapshot(conn):
    """Everything a failed operation must leave unchanged."""
    return {
        "trips": conn.execute("SELECT * FROM trip ORDER BY trip_id").fetchall(),
        "vehicles": conn.execute("SELECT * FROM vehicle ORDER BY vehicle_id").fetchall(),
        "batteries": conn.execute("SELECT * FROM battery ORDER BY battery_id").fetchall(),
        "swaps": conn.execute("SELECT * FROM battery_swap ORDER BY swap_id").fetchall(),
        "tickets": conn.execute("SELECT * FROM maintenance_ticket ORDER BY ticket_id").fetchall(),
        "relocations": conn.execute("SELECT * FROM relocation_task ORDER BY task_id").fetchall(),
    }


def assert_rejected(conn, action, match):
    """Run action in a savepoint, expect a database error, and verify nothing changed."""
    before = snapshot(conn)
    with pytest.raises(psycopg.Error, match=match):
        with conn.transaction():
            action()
    assert snapshot(conn) == before, "failed operation left a partial change behind"


def active_trips(conn, **where):
    cond = " AND ".join(f"{k} = %s" for k in where)
    return val(conn, f"SELECT COUNT(*) FROM trip WHERE trip_status = 'active' AND {cond}", tuple(where.values()))


# ---------------------------------------------------------------------------
# FR2 / Rule 3: rental eligibility
# ---------------------------------------------------------------------------
class TestRentalEligibility:
    def test_19_percent_rejected_20_percent_permitted(self, conn, world):
        v19 = lime_vehicle(conn, world, charge=19)
        v20 = lime_vehicle(conn, world, charge=20)

        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v19), "minimum 20%")
        assert vehicle(conn, v19)["status"] == "available"

        start_trip(conn, world, world.rider1, v20)
        assert vehicle(conn, v20)["status"] == "in_use"

    def test_missing_battery_blocks_rental(self, conn, world):
        v = add_vehicle(conn, world, world.lime, battery=None)
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v), "no installed battery")

    @pytest.mark.parametrize("bat_status", ["charging", "damaged", "retired"])
    def test_unserviceable_battery_blocks_rental(self, conn, world, bat_status):
        v = lime_vehicle(conn, world, charge=90, bat_status=bat_status)
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v), "Rule 3")

    @pytest.mark.parametrize("status", ["maintenance", "relocating", "retired", "in_use"])
    def test_unavailable_vehicle_blocks_rental(self, conn, world, status):
        v = lime_vehicle(conn, world, status=status)
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v), f"currently {status}")


# ---------------------------------------------------------------------------
# Rule 2: no overlapping active rentals
# ---------------------------------------------------------------------------
class TestOverlappingRentals:
    def test_second_rider_cannot_take_vehicle_in_use(self, conn, world):
        v = lime_vehicle(conn, world)
        start_trip(conn, world, world.rider1, v)
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider2, v), "currently in_use")
        assert active_trips(conn, vehicle_id=v) == 1
        assert active_trips(conn, rider_id=world.rider2) == 0

    def test_active_rider_cannot_start_second_trip(self, conn, world):
        v1 = lime_vehicle(conn, world)
        v2 = lime_vehicle(conn, world)
        start_trip(conn, world, world.rider1, v1)
        # The start trigger marks v2 in_use before the unique index rejects the row;
        # assert_rejected also proves that change is rolled back with the statement.
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v2),
                        "idx_one_active_trip_per_rider")
        assert vehicle(conn, v2)["status"] == "available"
        assert active_trips(conn, rider_id=world.rider1) == 1

    def test_two_sessions_competing_for_one_vehicle(self, test_dsn):
        """Two concurrent connections request the same vehicle; exactly one wins."""
        with psycopg.connect(test_dsn, row_factory=dict_row_factory()) as setup:
            w = build_world(setup)
            v = lime_vehicle(setup, w)
            setup.commit()

        a = psycopg.connect(test_dsn, row_factory=dict_row_factory())
        b = psycopg.connect(test_dsn, row_factory=dict_row_factory())
        outcome = {}

        def session_b():
            try:
                start_trip(b, w, w.rider2, v)
                b.commit()
                outcome["b"] = "started"
            except psycopg.Error as e:
                b.rollback()
                outcome["b"] = str(e)

        try:
            start_trip(a, w, w.rider1, v)           # holds the vehicle row lock, not committed yet
            t = threading.Thread(target=session_b)
            t.start()
            time.sleep(0.5)
            assert t.is_alive(), "session B should be waiting on session A's row lock"
            a.commit()
            t.join(timeout=10)
            assert "currently in_use" in outcome["b"]
            with psycopg.connect(test_dsn, row_factory=dict_row_factory()) as check:
                assert active_trips(check, vehicle_id=v) == 1
                assert vehicle(check, v)["status"] == "in_use"
        finally:
            a.close()
            b.close()


def dict_row_factory():
    from psycopg.rows import dict_row
    return dict_row


# ---------------------------------------------------------------------------
# FR3 / Rules 4, 5, 8, 12: trip completion
# ---------------------------------------------------------------------------
class TestTripCompletion:
    def test_completion_updates_location_battery_and_status(self, conn, world):
        v = lime_vehicle(conn, world, charge=80)
        trip = start_trip(conn, world, world.rider1, v)
        complete_trip(conn, world, trip, charge=72)

        t = conn.execute("SELECT * FROM trip WHERE trip_id = %s", (trip,)).fetchone()
        assert t["trip_status"] == "completed"
        assert t["end_zone_id"] == world.zone_b                  # derived from the end rack
        assert (float(t["end_latitude"]), float(t["end_longitude"])) == (world.rack_b_lat, world.rack_b_lon)

        state = vehicle(conn, v)
        assert state["status"] == "available"
        assert state["charge"] == 72
        assert (float(state["lat"]), float(state["lon"])) == (world.rack_b_lat, world.rack_b_lon)

    def test_completion_below_20_percent_sends_vehicle_to_maintenance(self, conn, world):
        v = lime_vehicle(conn, world, charge=30)
        trip = start_trip(conn, world, world.rider1, v)
        complete_trip(conn, world, trip, charge=15)
        assert vehicle(conn, v)["status"] == "maintenance"

    def test_end_time_must_follow_start_time(self, conn, world):
        trip = start_trip(conn, world, world.rider1, lime_vehicle(conn, world))
        assert_rejected(conn, lambda: complete_trip(conn, world, trip, end=T_BEFORE), "trip_check")

    def test_distance_must_be_nonnegative(self, conn, world):
        trip = start_trip(conn, world, world.rider1, lime_vehicle(conn, world))
        assert_rejected(conn, lambda: complete_trip(conn, world, trip, distance=-0.5), "distance_check")

    def test_end_charge_must_be_0_to_100(self, conn, world):
        trip = start_trip(conn, world, world.rider1, lime_vehicle(conn, world))
        assert_rejected(conn, lambda: complete_trip(conn, world, trip, charge=101), "end_battery_charge_check")

    def test_completion_requires_designated_rack(self, conn, world):
        trip = start_trip(conn, world, world.rider1, lime_vehicle(conn, world))
        assert_rejected(conn, lambda: conn.execute(
            "UPDATE trip SET end_time = %s, distance = 1.0, trip_status = 'completed' WHERE trip_id = %s",
            (T1, trip)), "end_parking_area_id")

    def test_start_zone_must_match_start_rack(self, conn, world):
        """Rule 8: a rack belongs to one zone, so a trip's start zone must be its rack's zone."""
        v = lime_vehicle(conn, world)
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v, zone=world.zone_b), "Rule 8")
        assert vehicle(conn, v)["status"] == "available"

    def test_start_zone_is_derived_from_rack_when_omitted(self, conn, world):
        v = lime_vehicle(conn, world)
        trip = val(conn, "INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_latitude, "
                         "start_longitude, start_time, trip_status) VALUES (%s, %s, %s, 33.7528, -84.3861, %s, "
                         "'active') RETURNING trip_id", (world.rider1, v, world.rack_a, T0))
        assert val(conn, "SELECT start_zone_id FROM trip WHERE trip_id = %s", (trip,)) == world.zone_a


# ---------------------------------------------------------------------------
# Rule 10: technicians only work on their own provider's vehicles
# ---------------------------------------------------------------------------
class TestTechnicianProvider:
    def test_maintenance_assignment(self, conn, world):
        v = lime_vehicle(conn, world)
        assert_rejected(conn, lambda: conn.execute(
            "INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status) "
            "VALUES (%s, %s, 'Brake', 'high', 'in_progress')", (v, world.bird_tech)), "Rule 10")
        conn.execute("INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status) "
                     "VALUES (%s, %s, 'Brake', 'high', 'in_progress')", (v, world.lime_tech))
        assert vehicle(conn, v)["status"] == "maintenance"

    def test_relocation_assignment(self, conn, world):
        v = lime_vehicle(conn, world)
        sql = ("INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status) "
               "VALUES (%s, %s, %s, %s, 'in_progress')")
        assert_rejected(conn, lambda: conn.execute(sql, (v, world.rack_a, world.rack_b, world.bird_tech)), "Rule 10")
        conn.execute(sql, (v, world.rack_a, world.rack_b, world.lime_tech))
        assert vehicle(conn, v)["status"] == "relocating"

    def test_battery_swap_assignment(self, conn, world):
        old = add_battery(conn, world.lime, 50)
        v = add_vehicle(conn, world, world.lime, old)
        spare = add_battery(conn, world.lime, 95)
        sql = ("INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id) "
               "VALUES (%s, %s, %s, %s)")
        assert_rejected(conn, lambda: conn.execute(sql, (v, old, spare, world.bird_tech)), "Rule 10")
        conn.execute(sql, (v, old, spare, world.lime_tech))
        assert vehicle(conn, v)["battery"] == spare


# ---------------------------------------------------------------------------
# FR5 / Rule 7: battery swaps
# ---------------------------------------------------------------------------
SWAP = ("INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id) "
        "VALUES (%s, %s, %s, %s)")


class TestBatterySwap:
    def test_valid_swap_installs_spare_and_restores_availability(self, conn, world):
        low = add_battery(conn, world.lime, 10)
        v = add_vehicle(conn, world, world.lime, low, status="maintenance")
        spare = add_battery(conn, world.lime, 95)
        conn.execute(SWAP, (v, low, spare, world.lime_tech))
        state = vehicle(conn, v)
        assert state["battery"] == spare
        assert state["status"] == "available"
        assert val(conn, "SELECT COUNT(*) FROM battery_swap WHERE vehicle_id = %s", (v,)) == 1

    def test_removed_battery_must_be_the_installed_one(self, conn, world):
        v = lime_vehicle(conn, world)
        not_installed = add_battery(conn, world.lime, 40)
        spare = add_battery(conn, world.lime, 95)
        assert_rejected(conn, lambda: conn.execute(SWAP, (v, not_installed, spare, world.lime_tech)),
                        "not currently installed")

    def test_spare_already_installed_elsewhere_rejected(self, conn, world):
        old = add_battery(conn, world.lime, 40)
        v = add_vehicle(conn, world, world.lime, old)
        other_bat = add_battery(conn, world.lime, 90)
        add_vehicle(conn, world, world.lime, other_bat)
        assert_rejected(conn, lambda: conn.execute(SWAP, (v, old, other_bat, world.lime_tech)),
                        "already installed")

    def test_spare_from_other_provider_rejected(self, conn, world):
        old = add_battery(conn, world.lime, 40)
        v = add_vehicle(conn, world, world.lime, old)
        bird_spare = add_battery(conn, world.bird, 95)
        assert_rejected(conn, lambda: conn.execute(SWAP, (v, old, bird_spare, world.lime_tech)),
                        "must be serviceable and owned")

    def test_unserviceable_spare_rejected(self, conn, world):
        old = add_battery(conn, world.lime, 40)
        v = add_vehicle(conn, world, world.lime, old)
        damaged = add_battery(conn, world.lime, 95, "damaged")
        assert_rejected(conn, lambda: conn.execute(SWAP, (v, old, damaged, world.lime_tech)),
                        "must be serviceable and owned")

    def test_same_battery_cannot_replace_itself(self, conn, world):
        old = add_battery(conn, world.lime, 40)
        v = add_vehicle(conn, world, world.lime, old)
        # The BEFORE trigger sees the battery as already installed and rejects it
        # before the table's CHECK (removed <> installed) is evaluated.
        assert_rejected(conn, lambda: conn.execute(SWAP, (v, old, old, world.lime_tech)),
                        "already installed|battery_swap_check")


# ---------------------------------------------------------------------------
# FR6 / FR7 / Rules 9, 11, 12: maintenance and relocation
# ---------------------------------------------------------------------------
def open_ticket(conn, v, priority="medium"):
    return val(conn, "INSERT INTO maintenance_ticket (vehicle_id, issue_description, priority, status) "
                     "VALUES (%s, 'Issue', %s, 'open') RETURNING ticket_id", (v, priority))


def close_ticket(conn, ticket, tech):
    conn.execute("UPDATE maintenance_ticket SET technician_id = %s, status = 'closed', "
                 "completion_time = %s, resolution_notes = 'Fixed' WHERE ticket_id = %s", (tech, T1, ticket))


RELOCATE = ("INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING task_id")


class TestMaintenanceAndRelocation:
    def test_open_ticket_blocks_rental(self, conn, world):
        v = lime_vehicle(conn, world)
        open_ticket(conn, v)
        assert vehicle(conn, v)["status"] == "maintenance"
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v), "currently maintenance")

    def test_vehicle_stays_unavailable_until_last_ticket_closes(self, conn, world):
        v = lime_vehicle(conn, world)
        first, second = open_ticket(conn, v), open_ticket(conn, v, "high")
        close_ticket(conn, first, world.lime_tech)
        assert vehicle(conn, v)["status"] == "maintenance"
        close_ticket(conn, second, world.lime_tech)
        assert vehicle(conn, v)["status"] == "available"

    def test_closing_ticket_keeps_low_battery_vehicle_unavailable(self, conn, world):
        v = lime_vehicle(conn, world, charge=12)
        close_ticket(conn, open_ticket(conn, v), world.lime_tech)
        assert vehicle(conn, v)["status"] == "maintenance"

    def test_in_progress_ticket_requires_technician(self, conn, world):
        v = lime_vehicle(conn, world)
        assert_rejected(conn, lambda: conn.execute(
            "INSERT INTO maintenance_ticket (vehicle_id, issue_description, priority, status) "
            "VALUES (%s, 'x', 'low', 'in_progress')", (v,)), "maintenance_ticket_check")

    def test_closed_ticket_requires_completion_time_and_notes(self, conn, world):
        v = lime_vehicle(conn, world)
        t = open_ticket(conn, v)
        assert_rejected(conn, lambda: conn.execute(
            "UPDATE maintenance_ticket SET technician_id = %s, status = 'closed' WHERE ticket_id = %s",
            (world.lime_tech, t)), "maintenance_ticket_check")

    def test_closing_ticket_does_not_release_active_rental(self, conn, world):
        v = lime_vehicle(conn, world)
        start_trip(conn, world, world.rider1, v)
        t = open_ticket(conn, v)                  # reported mid-ride; vehicle stays in_use
        close_ticket(conn, t, world.lime_tech)
        assert vehicle(conn, v)["status"] == "in_use", \
            "closing a ticket made a vehicle with an active trip rentable"
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider2, v), "currently in_use")

    def test_ticket_open_at_trip_end_holds_vehicle_for_maintenance(self, conn, world):
        v = lime_vehicle(conn, world)
        trip = start_trip(conn, world, world.rider1, v)
        open_ticket(conn, v)                      # reported mid-ride
        complete_trip(conn, world, trip)
        assert vehicle(conn, v)["status"] == "maintenance"

    def test_closing_ticket_does_not_release_retired_vehicle(self, conn, world):
        v = lime_vehicle(conn, world, status="retired")
        close_ticket(conn, open_ticket(conn, v), world.lime_tech)
        assert vehicle(conn, v)["status"] == "retired", \
            "closing a ticket brought a retired vehicle back into service"

    def test_relocation_completion_moves_vehicle(self, conn, world):
        v = lime_vehicle(conn, world)
        task = val(conn, RELOCATE, (v, world.rack_a, world.rack_b, world.lime_tech, "in_progress"))
        assert vehicle(conn, v)["status"] == "relocating"
        conn.execute("UPDATE relocation_task SET status = 'completed', completion_time = %s WHERE task_id = %s",
                     (T1, task))
        state = vehicle(conn, v)
        assert state["status"] == "available"
        assert (float(state["lat"]), float(state["lon"])) == (world.rack_b_lat, world.rack_b_lon)

    def test_relocation_needs_different_racks(self, conn, world):
        v = lime_vehicle(conn, world)
        assert_rejected(conn, lambda: conn.execute(
            RELOCATE, (v, world.rack_a, world.rack_a, world.lime_tech, "pending")), "relocation_task_check")

    def test_vehicle_on_trip_cannot_be_relocated(self, conn, world):
        v = lime_vehicle(conn, world)
        start_trip(conn, world, world.rider1, v)
        assert_rejected(conn, lambda: conn.execute(
            RELOCATE, (v, world.rack_a, world.rack_b, world.lime_tech, "pending")), "Rule 11")

    def test_vehicle_being_relocated_cannot_be_rented(self, conn, world):
        v = lime_vehicle(conn, world)
        conn.execute(RELOCATE, (v, world.rack_a, world.rack_b, world.lime_tech, "pending"))
        assert_rejected(conn, lambda: start_trip(conn, world, world.rider1, v), "currently relocating")
