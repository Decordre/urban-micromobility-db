"""
Generate db/seeds/03_seed_data.sql: a deterministic, simulated week of GSU
campus micromobility operations (Mon 2026-11-16 to Sun 2026-11-22).

What is real and what is simulated
  * Trip DISTANCE and DURATION come from public Chicago 2020 e-scooter trips
    (data/source/chicago_escooter_2020_sample.csv, see fetch_source_sample.py).
    Lime vehicles take Lime rows, Bird vehicles take Bird rows, in file order.
    Chicago has no e-bikes, so e-bike rides also use scooter measurements
    (a stated project assumption).
  * Everything else is simulated: riders, vehicles, campus racks, timestamps,
    battery drain, maintenance tickets, relocations and battery swaps.

The script replays events in time order against an in-memory copy of the
fleet that mirrors the rules in db/02_triggers.sql, so every generated write
is one the triggers accept. Same input file -> byte-identical SQL output.

Usage:  python scripts/generate_seed.py
Writes: db/seeds/03_seed_data.sql
        data/generated/trip_schedule.csv   (one row per trip, with source ref)
"""

import csv
import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_CSV = ROOT / "data" / "source" / "chicago_escooter_2020_sample.csv"
SEED_SQL = ROOT / "db" / "seeds" / "03_seed_data.sql"
SCHEDULE_CSV = ROOT / "data" / "generated" / "trip_schedule.csv"

RNG_SEED = 6710          # course number; only used for minute jitter and rider choice
MIN_RENT_CHARGE = 20     # Rule 3
DRAIN_PER_KM = {"e-scooter": 5.0, "e-bike": 3.5}   # % of battery per km (assumption)

# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------
PROVIDERS = {
    1: ("Lime Atlanta", "ops-atl@lime.example.com | 404-555-0101", "lime"),
    2: ("Bird GSU Fleet", "gsu-support@bird.example.com | 404-555-0102", "bird"),
}
TYPES = {1: "e-scooter", 2: "e-bike"}
ZONES = {
    1: ("GSU Central Core (Gilmer & Hurt Park)", "Library North, Kell Hall, and Hurt Park plaza"),
    2: ("GSU Student Center & Rec Hub", "44 Courtland St SE & 101 Piedmont Ave SE corridor"),
    3: ("GSU Piedmont North & Commons", "141 Piedmont Ave NE student housing perimeter"),
}
# rack_id: (zone_id, name, lat, lon)
RACKS = {
    1: (1, "Gilmer St / Library North Rack", "33.752800", "-84.386100"),
    2: (2, "Student Center Courtland Plaza", "33.754500", "-84.384900"),
    3: (3, "University Commons Piedmont Rack", "33.757800", "-84.382400"),
}
LN, SC, UC = 1, 2, 3

RIDERS = [
    ("Jordan Vance", "jvance99@example.edu"),
    ("Taylor Brooks", "tbrooks42@example.edu"),
    ("Casey Morgan", "cmorgan15@example.edu"),
    ("Avery Collins", "acollins07@example.edu"),
    ("Riley Patel", "rpatel23@example.edu"),
    ("Morgan Lee", "mlee88@example.edu"),
    ("Jamie Okoro", "jokoro31@example.edu"),
    ("Dakota Nguyen", "dnguyen12@example.edu"),
    ("Skyler Ramirez", "sramirez54@example.edu"),
    ("Quinn Harper", "qharper76@example.edu"),
    ("Emerson Diaz", "ediaz40@example.edu"),
    ("Rowan Mitchell", "rmitchell65@example.edu"),
    ("Hayden Kim", "hkim19@example.edu"),
]
TECHNICIANS = {  # id: (provider_id, name, contact)
    1: (1, "Marcus Sterling", "m.sterling@lime.example.com"),
    2: (2, "Elena Rostova", "e.rostova@bird.example.com"),
    3: (1, "Priya Natarajan", "p.natarajan@lime.example.com"),
    4: (2, "Samuel Okafor", "s.okafor@bird.example.com"),
}
# battery_id: (provider_id, start-of-week charge, service_status, note)
BATTERIES = {
    1: (1, 88, "serviceable", "in vehicle 1"),
    2: (1, 64, "serviceable", "in vehicle 2"),
    3: (1, 14, "serviceable", "in vehicle 3 - low (<20%), blocks rental"),
    4: (2, 92, "serviceable", "in vehicle 4"),
    5: (1, 100, "serviceable", "spare Lime battery kept for live FR5 demo"),
    6: (2, 98, "serviceable", "spare Bird battery kept for live FR5 demo"),
    7: (1, 81, "serviceable", "in vehicle 5"),
    8: (1, 73, "serviceable", "in vehicle 6"),
    9: (2, 86, "serviceable", "in vehicle 7"),
    10: (2, 69, "serviceable", "in vehicle 8"),
    11: (2, 90, "serviceable", "in vehicle 9"),
    12: (2, 58, "serviceable", "in vehicle 10"),
    13: (1, 95, "serviceable", "spare Lime battery used in Nov 19 swap"),
    14: (2, 40, "charging", "Bird battery on the charger (not installable)"),
    15: (2, 96, "serviceable", "spare Bird battery used in Nov 21 swap"),
}
# vehicle_id: (provider_id, type_id, battery_id, start rack)
VEHICLES = {
    1: (1, 1, 1, LN),
    2: (1, 2, 2, SC),
    3: (1, 1, 3, LN),
    4: (2, 1, 4, UC),
    5: (1, 1, 7, LN),
    6: (1, 2, 8, UC),
    7: (2, 1, 9, LN),
    8: (2, 1, 10, SC),
    9: (2, 2, 11, UC),
    10: (2, 2, 12, SC),
}
LOW_DEMO_VEHICLE = 3      # kept untouched at 14% for the FR2/FR4 demo

# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------
WEEK_START = datetime(2026, 11, 16)   # Monday
# (hour, minute_lo, minute_hi, preferred start racks, preferred end racks)
# Morning: housing (Commons) -> classes. Afternoon/evening: back to housing.
WEEKDAY_SLOTS = [
    (8, 0, 20, [UC], [LN, SC]),
    (8, 30, 50, [UC], [SC, LN]),
    (12, 5, 25, [LN], [SC, UC]),
    (15, 30, 50, [SC], [LN, UC]),
    (17, 10, 35, [LN, SC], [UC]),
]
WEEKEND_SLOTS = {
    5: [(11, 20, 40, [UC], [SC]), (14, 0, 20, [SC], [UC]), (20, 30, 50, [SC], [UC])],  # Sat
    6: [(10, 40, 59, [UC], [LN]), (16, 20, 40, [LN], [UC])],                           # Sun
}


def at(day: int, hh: int, mm: int) -> datetime:
    return WEEK_START + timedelta(days=day, hours=hh, minutes=mm)


# Maintenance tickets: (ticket_id, vehicle, priority, issue, open, assign(time, tech) | None,
#                       close(time, notes) | None)
TICKETS = [
    (1, 2, "low", "Front tire pressure low", at(0, 6, 0),
     (at(0, 6, 30), 1), (at(0, 10, 0), "Inflated to 50 PSI and checked valve")),
    (2, 7, "high", "Brake cable loose", at(1, 10, 0),
     (at(1, 11, 0), 2), (at(1, 15, 30), "Re-tensioned rear brake cable and road-tested")),
    (3, 2, "medium", "Kickstand spring worn", at(2, 6, 0),
     (at(2, 7, 0), 3), (at(2, 12, 0), "Replaced kickstand spring assembly")),
    (4, 5, "low", "Display flickering", at(3, 9, 15),
     (at(4, 8, 30), 3), (at(4, 11, 0), "Reseated display ribbon connector")),
    (5, 8, "high", "Throttle sticking", at(4, 13, 0),
     (at(4, 13, 30), 4), (at(4, 16, 45), "Cleaned and lubricated throttle housing")),
    (6, 2, "medium", "Rear brake squeal", at(5, 8, 0), None, None),
    (7, 9, "critical", "Pedal-assist sensor fault", at(6, 18, 0), (at(6, 18, 40), 4), None),
    (8, 6, "low", "Headlight out", at(6, 20, 0), None, None),
]
# Battery swaps: (time, provider, spare battery). The vehicle chosen is that
# provider's lowest-charge vehicle at rest (excluding the low demo vehicle).
SWAPS = [(at(3, 7, 0), 1, 13), (at(5, 7, 0), 2, 15)]
# Morning rebalancing check at 06:30, Tue-Sun.
RELOCATION_CHECKS = [at(d, 6, 30) for d in range(1, 7)]
RELOCATION_TECH = {1: [1, 3], 2: [2, 4]}   # alternate technicians per provider


# ---------------------------------------------------------------------------
# Simulation state
# ---------------------------------------------------------------------------
@dataclass
class Vehicle:
    vid: int
    provider: int
    vtype: str
    battery: int
    rack: int
    status: str = "available"
    busy_until: datetime = WEEK_START


def sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def ts(t: datetime) -> str:
    return f"'{t:%Y-%m-%d %H:%M:%S}'"


class Sim:
    def __init__(self) -> None:
        self.rng = random.Random(RNG_SEED)
        self.charge = {b: v[1] for b, v in BATTERIES.items()}
        self.bat_status = {b: v[2] for b, v in BATTERIES.items()}
        self.veh = {
            vid: Vehicle(vid, p, TYPES[t], b, r) for vid, (p, t, b, r) in VEHICLES.items()
        }
        self.open_tickets: dict[int, set[int]] = {vid: set() for vid in VEHICLES}
        self.rider_busy = {rid: WEEK_START for rid in range(1, len(RIDERS) + 1)}
        self.source = {"lime": [], "bird": []}
        with SOURCE_CSV.open() as f:
            for row in csv.DictReader(f):
                self.source[row["vendor"]].append(row)
        self.source_pos = {"lime": 0, "bird": 0}
        self.fixed_times = {vid: [] for vid in VEHICLES}   # times a vehicle must be at rest
        for t in TICKETS:
            self.fixed_times[t[1]].append(t[4])
        self.sql: list[str] = []
        self.schedule_rows: list[dict] = []
        self.trip_id = self.swap_id = self.task_id = 0
        self.reloc_turn = {1: 0, 2: 0}

    # --- helpers ----------------------------------------------------------
    def rentable(self, v: Vehicle, t: datetime) -> bool:
        return (v.status == "available" and v.busy_until <= t
                and self.bat_status[v.battery] == "serviceable"
                and self.charge[v.battery] >= MIN_RENT_CHARGE)

    def reevaluate(self, v: Vehicle) -> None:
        """Rule 12, as in the completion/close/relocation triggers."""
        ok = not self.open_tickets[v.vid] and self.charge[v.battery] >= MIN_RENT_CHARGE
        v.status = "available" if ok else "maintenance"

    def next_source(self, provider: int) -> dict:
        vendor = PROVIDERS[provider][2]
        return self.source[vendor][self.source_pos[vendor]]

    # --- events -----------------------------------------------------------
    def trip(self, start: datetime, start_racks: list[int], end_racks: list[int]) -> None:
        for rack in start_racks:
            cands = [v for v in self.veh.values() if v.rack == rack and self.rentable(v, start)]
            cands.sort(key=lambda v: (-self.charge[v.battery], v.vid))
            for v in cands:
                src = self.next_source(v.provider)
                end = start + timedelta(seconds=int(src["duration_s"]))
                if any(start <= ft <= end for ft in self.fixed_times[v.vid]):
                    continue
                riders = [r for r, busy in self.rider_busy.items() if busy <= start]
                rider = self.rng.choice(riders)
                end_rack = next(r for r in end_racks if r != rack)
                self._emit_trip(v, rider, rack, end_rack, start, end, src)
                return
        raise RuntimeError(f"No rentable vehicle for slot at {start} from racks {start_racks}")

    def _emit_trip(self, v, rider, rack, end_rack, start, end, src) -> None:
        self.source_pos[PROVIDERS[v.provider][2]] += 1
        self.trip_id += 1
        km = int(src["distance_m"]) / 1000
        start_charge = self.charge[v.battery]
        end_charge = max(0, start_charge - max(1, math.ceil(km * DRAIN_PER_KM[v.vtype])))
        zone, _, lat, lon = RACKS[rack]
        self.sql.append(
            f"-- Trip {self.trip_id}: rider {rider}, vehicle {v.vid} ({PROVIDERS[v.provider][0]} {v.vtype}), "
            f"{RACKS[rack][1]} -> {RACKS[end_rack][1]}; source {src['vendor']} {src['source_trip_id']}\n"
            f"INSERT INTO trip (trip_id, rider_id, vehicle_id, start_parking_area_id, start_zone_id, "
            f"start_latitude, start_longitude, start_time, trip_status)\n"
            f"VALUES ({self.trip_id}, {rider}, {v.vid}, {rack}, {zone}, {lat}, {lon}, {ts(start)}, 'active');\n"
            f"UPDATE trip SET end_parking_area_id = {end_rack}, end_time = {ts(end)}, "
            f"distance = {km:.2f}, end_battery_charge = {end_charge}, trip_status = 'completed'\n"
            f"WHERE trip_id = {self.trip_id};"
        )
        self.schedule_rows.append({
            "trip_id": self.trip_id,
            "source_trip_id": src["source_trip_id"],
            "source_vendor": src["vendor"],
            "rider_id": rider,
            "vehicle_id": v.vid,
            "provider": PROVIDERS[v.provider][0],
            "vehicle_type": v.vtype,
            "start_rack": RACKS[rack][1],
            "end_rack": RACKS[end_rack][1],
            "start_time": f"{start:%Y-%m-%d %H:%M:%S}",
            "end_time": f"{end:%Y-%m-%d %H:%M:%S}",
            "duration_s": src["duration_s"],
            "distance_km": f"{km:.2f}",
            "start_charge": start_charge,
            "end_charge": end_charge,
        })
        # state after the completion trigger
        self.charge[v.battery] = end_charge
        v.rack = end_rack
        v.busy_until = end
        self.rider_busy[rider] = end
        self.reevaluate(v)

    def ticket_open(self, tid, vid, priority, issue, t) -> None:
        v = self.veh[vid]
        assert v.busy_until <= t, f"ticket {tid}: vehicle {vid} is mid-trip at {t}"
        self.sql.append(
            f"-- Ticket {tid} opened on vehicle {vid}\n"
            f"INSERT INTO maintenance_ticket (ticket_id, vehicle_id, issue_description, priority, status, opening_time)\n"
            f"VALUES ({tid}, {vid}, {sql_str(issue)}, '{priority}', 'open', {ts(t)});"
        )
        self.open_tickets[vid].add(tid)
        if v.status == "available":
            v.status = "maintenance"

    def ticket_assign(self, tid, vid, tech) -> None:
        assert TECHNICIANS[tech][0] == self.veh[vid].provider
        self.sql.append(
            f"UPDATE maintenance_ticket SET technician_id = {tech}, status = 'in_progress' WHERE ticket_id = {tid};"
        )

    def ticket_close(self, tid, vid, t, notes) -> None:
        self.sql.append(
            f"UPDATE maintenance_ticket SET status = 'closed', completion_time = {ts(t)}, "
            f"resolution_notes = {sql_str(notes)} WHERE ticket_id = {tid};"
        )
        self.open_tickets[vid].discard(tid)
        if not self.open_tickets[vid] and self.charge[self.veh[vid].battery] >= MIN_RENT_CHARGE:
            self.veh[vid].status = "available"

    def swap(self, t, provider, spare) -> None:
        cands = [v for v in self.veh.values()
                 if v.provider == provider and v.vid != LOW_DEMO_VEHICLE
                 and v.busy_until <= t and v.status in ("available", "maintenance")]
        v = min(cands, key=lambda v: (self.charge[v.battery], v.vid))
        tech = RELOCATION_TECH[provider][0]
        self.swap_id += 1
        old = v.battery
        self.sql.append(
            f"-- Swap {self.swap_id}: vehicle {v.vid} battery {old} ({self.charge[old]}%) -> spare {spare} "
            f"({self.charge[spare]}%); removed battery goes on the charger\n"
            f"INSERT INTO battery_swap (swap_id, vehicle_id, removed_battery_id, installed_battery_id, technician_id, replacement_timestamp)\n"
            f"VALUES ({self.swap_id}, {v.vid}, {old}, {spare}, {tech}, {ts(t)});\n"
            f"UPDATE battery SET service_status = 'charging' WHERE battery_id = {old};"
        )
        v.battery = spare
        self.bat_status[old] = "charging"
        if v.status == "maintenance" and not self.open_tickets[v.vid] and self.charge[spare] >= MIN_RENT_CHARGE:
            v.status = "available"

    def relocation_check(self, t) -> None:
        counts = {r: [v for v in self.veh.values() if v.rack == r and self.rentable(v, t)] for r in RACKS}
        src = max(RACKS, key=lambda r: (len(counts[r]), -r))
        dst = min(RACKS, key=lambda r: (len(counts[r]), r))
        if len(counts[src]) - len(counts[dst]) < 2:
            return
        v = max(counts[src], key=lambda v: (self.charge[v.battery], -v.vid))
        techs = RELOCATION_TECH[v.provider]
        tech = techs[self.reloc_turn[v.provider] % len(techs)]
        self.reloc_turn[v.provider] += 1
        self.task_id += 1
        done = t + timedelta(minutes=15 + self.rng.randint(0, 10))
        self.sql.append(
            f"-- Relocation {self.task_id}: rebalance vehicle {v.vid} {RACKS[src][1]} ({len(counts[src])} rentable) "
            f"-> {RACKS[dst][1]} ({len(counts[dst])} rentable)\n"
            f"INSERT INTO relocation_task (task_id, vehicle_id, origin_area_id, destination_area_id, technician_id, status, creation_time)\n"
            f"VALUES ({self.task_id}, {v.vid}, {src}, {dst}, {tech}, 'in_progress', {ts(t)});\n"
            f"UPDATE relocation_task SET status = 'completed', completion_time = {ts(done)} WHERE task_id = {self.task_id};"
        )
        v.rack = dst
        v.busy_until = done
        self.reevaluate(v)

    # --- driver -----------------------------------------------------------
    def run(self) -> None:
        events = []   # (time, order, callable)
        for day in range(7):
            slots = WEEKDAY_SLOTS if day < 5 else WEEKEND_SLOTS[day]
            for hh, lo, hi, s_racks, e_racks in slots:
                t = at(day, hh, self.rng.randint(lo, hi))
                events.append((t, 3, lambda t=t, s=s_racks, e=e_racks: self.trip(t, s, e)))
        for tid, vid, pr, issue, opened, assign, close in TICKETS:
            events.append((opened, 1, lambda a=(tid, vid, pr, issue, opened): self.ticket_open(*a)))
            if assign:
                events.append((assign[0], 1, lambda a=(tid, vid, assign[1]): self.ticket_assign(*a)))
            if close:
                events.append((close[0], 1, lambda a=(tid, vid, close[0], close[1]): self.ticket_close(*a)))
        for t, provider, spare in SWAPS:
            events.append((t, 2, lambda a=(t, provider, spare): self.swap(*a)))
        for t in RELOCATION_CHECKS:
            events.append((t, 0, lambda t=t: self.relocation_check(t)))
        events.sort(key=lambda e: (e[0], e[1]))
        current_day = None
        for t, _, fn in events:
            if t.date() != current_day:
                current_day = t.date()
                self.sql.append(f"\n-- ---------------- {t:%A %Y-%m-%d} ----------------")
            fn()


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def reference_sql() -> str:
    out = []
    out.append("INSERT INTO provider (provider_id, provider_name, contact_information) VALUES\n" + ",\n".join(
        f"({i}, {sql_str(n)}, {sql_str(c)})" for i, (n, c, _) in PROVIDERS.items()) + ";")
    out.append("INSERT INTO vehicle_type (type_id, type_name) VALUES\n" + ",\n".join(
        f"({i}, {sql_str(n)})" for i, n in TYPES.items()) + ";")
    out.append("INSERT INTO service_zone (zone_id, zone_name, geographical_boundaries) VALUES\n" + ",\n".join(
        f"({i}, {sql_str(n)}, {sql_str(b)})" for i, (n, b) in ZONES.items()) + ";")
    out.append("INSERT INTO parking_area (parking_area_id, zone_id, name, center_latitude, center_longitude) VALUES\n" + ",\n".join(
        f"({i}, {z}, {sql_str(n)}, {la}, {lo})" for i, (z, n, la, lo) in RACKS.items()) + ";")
    out.append("-- Synthetic riders (no real student PII)\n"
               "INSERT INTO rider (rider_id, name, email_address) VALUES\n" + ",\n".join(
        f"({i}, {sql_str(n)}, {sql_str(e)})" for i, (n, e) in enumerate(RIDERS, 1)) + ";")
    out.append("INSERT INTO technician (technician_id, provider_id, name, contact_information) VALUES\n" + ",\n".join(
        f"({i}, {p}, {sql_str(n)}, {sql_str(c)})" for i, (p, n, c) in TECHNICIANS.items()) + ";")
    rows = []
    for i, (p, c, s, note) in BATTERIES.items():
        end = ";" if i == max(BATTERIES) else ","
        rows.append(f"({i}, {p}, {c}, '{s}'){end}  -- {note}")
    out.append("-- Batteries as of Monday 2026-11-16 00:00 (charges change as trips are replayed)\n"
               "INSERT INTO battery (battery_id, provider_id, charge_percentage, service_status) VALUES\n"
               + "\n".join(rows))
    rows = []
    for i, (p, t, b, r) in VEHICLES.items():
        _, rname, la, lo = RACKS[r]
        end = ";" if i == max(VEHICLES) else ","
        rows.append(f"({i}, {p}, {t}, {b}, 'available', {la}, {lo}){end}  -- {PROVIDERS[p][0]} {TYPES[t]} @ {rname}")
    out.append("-- Vehicles parked at their starting racks on Monday morning\n"
               "INSERT INTO vehicle (vehicle_id, provider_id, type_id, installed_battery_id, operational_status, current_latitude, current_longitude) VALUES\n"
               + "\n".join(rows))
    return "\n\n".join(out)


SEQUENCES = [
    ("provider", "provider_id"), ("vehicle_type", "type_id"), ("service_zone", "zone_id"),
    ("parking_area", "parking_area_id"), ("rider", "rider_id"), ("technician", "technician_id"),
    ("battery", "battery_id"), ("vehicle", "vehicle_id"), ("trip", "trip_id"),
    ("battery_swap", "swap_id"), ("maintenance_ticket", "ticket_id"), ("relocation_task", "task_id"),
]


def main() -> None:
    sim = Sim()
    sim.run()
    header = f"""-- =============================================================================
-- Synthetic Seed Data for Atlanta GSU E-Scooter & E-Bike Operations
-- File: 03_seed_data.sql
--
-- GENERATED by scripts/generate_seed.py - edit the script, not this file.
-- Simulated week: Monday 2026-11-16 to Sunday 2026-11-22 (campus local time).
-- Trip distance/duration: City of Chicago E-Scooter Trips 2020 (Lime & Bird rows,
--   data/source/chicago_escooter_2020_sample.csv). All other values are simulated.
-- All people and contact details are fictional.
--
-- Trips are inserted 'active' and then updated to 'completed' so the FR2/FR3
-- triggers maintain vehicle location, battery charge and status. Explicit IDs
-- keep the file readable; sequences are reset at the end.
-- Totals: {len(RIDERS)} riders, {len(VEHICLES)} vehicles, {len(BATTERIES)} batteries, {sim.trip_id} trips,
--         {len(TICKETS)} tickets, {sim.task_id} relocations, {sim.swap_id} battery swaps.
-- =============================================================================

BEGIN;
"""
    seq = "\n".join(
        f"SELECT setval(pg_get_serial_sequence('{t}', '{c}'), COALESCE((SELECT MAX({c}) FROM {t}), 1), "
        f"(SELECT MAX({c}) FROM {t}) IS NOT NULL);"
        for t, c in SEQUENCES)
    body = header + "\n" + reference_sql() + "\n\n-- Event replay in time order\n" + "\n".join(sim.sql) + \
        "\n\n-- Keep SERIAL sequences ahead of the explicit IDs used above\n" + seq + "\n\nCOMMIT;\n"
    SEED_SQL.write_text(body)

    SCHEDULE_CSV.parent.mkdir(parents=True, exist_ok=True)
    with SCHEDULE_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(sim.schedule_rows[0].keys()))
        w.writeheader()
        w.writerows(sim.schedule_rows)

    print(f"trips={sim.trip_id} relocations={sim.task_id} swaps={sim.swap_id} tickets={len(TICKETS)}")
    print(f"source rows used: lime={sim.source_pos['lime']} bird={sim.source_pos['bird']}")
    print(f"wrote {SEED_SQL.relative_to(ROOT)} and {SCHEDULE_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
