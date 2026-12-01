# Data dictionary

Atlanta GSU e-scooter and e-bike operations database (PostgreSQL 16).
Generated from the live catalog (`information_schema`, `pg_constraint`, `pg_indexes`) of a fresh load of
`db/01_schema.sql`, `db/02_triggers.sql` and `db/seeds/03_seed_data.sql` at commit `1473d22` (2026-11-30).
Example values come from the seed dataset.

## Conventions

- **SERIAL** columns are `integer` with a sequence default and serve as surrogate primary keys.
- Every foreign key is `ON DELETE RESTRICT`. History is kept, and a vehicle leaves service by being set to `retired`, never deleted (Rule 13).
- Timestamps are `timestamp without time zone` in campus local time (America/New_York).
- Coordinates are decimal degrees, `numeric(9,6)`. No latitude/longitude range check exists.
- Charges are whole percentages from 0 to 100. Distances are kilometres.
- "Trigger" in the Rules column means the rule is enforced in `db/02_triggers.sql` (see the trigger summary below), not by a column constraint.

## 12 tables at a glance

| Group | Table | One row is… | Seed rows |
|---|---|---|---|
| Reference | `provider` | a micromobility company | 2 |
| Reference | `vehicle_type` | a kind of vehicle | 2 |
| Reference | `service_zone` | an operating area around campus | 3 |
| Reference | `parking_area` | a designated rack inside one zone | 3 |
| Assets & people | `vehicle` | one scooter or e-bike, with its current state | 10 |
| Assets & people | `battery` | one removable battery, with its current state | 15 |
| Assets & people | `rider` | a (synthetic) customer | 13 |
| Assets & people | `technician` | a provider's field staff member | 4 |
| Events | `trip` | one rental | 30 |
| Events | `battery_swap` | one battery replacement | 2 |
| Events | `maintenance_ticket` | one reported fault | 8 |
| Events | `relocation_task` | one move of a vehicle between racks | 4 |

---

## Reference tables

### `provider`
A company operating vehicles (Lime, Bird). Owns vehicles, batteries and technicians.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `provider_id` | SERIAL | No | sequence | **PK** | Provider identifier | `1` |
| `provider_name` | varchar(100) | No | | **UNIQUE** (candidate key) | Display name | `Lime Atlanta` |
| `contact_information` | varchar(255) | No | | | Operations contact (fictional) | `ops-atl@lime.example.com \| 404-555-0101` |

### `vehicle_type`
Lookup of vehicle kinds shared by all providers.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `type_id` | SERIAL | No | sequence | **PK** | Type identifier | `2` |
| `type_name` | varchar(50) | No | | **UNIQUE** (candidate key) | Type name | `e-bike` |

### `service_zone`
An operating area around GSU used for demand and relocation reporting.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `zone_id` | SERIAL | No | sequence | **PK** | Zone identifier | `3` |
| `zone_name` | varchar(100) | No | | **UNIQUE** (candidate key) | Zone name | `GSU Piedmont North & Commons` |
| `geographical_boundaries` | text | No | | | Text description of the zone's extent | `141 Piedmont Ave NE student housing perimeter` |

### `parking_area`
A designated rack. Each rack belongs to exactly one zone (Rule 8). Trips start and end at racks.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `parking_area_id` | SERIAL | No | sequence | **PK** | Rack identifier | `1` |
| `zone_id` | integer | No | | **FK** → `service_zone` | Zone the rack is in | `1` |
| `name` | varchar(100) | No | | (not unique) | Rack name | `Gilmer St / Library North Rack` |
| `center_latitude` | numeric(9,6) | No | | | Rack centre latitude | `33.752800` |
| `center_longitude` | numeric(9,6) | No | | | Rack centre longitude | `-84.386100` |

---

## Assets and people

### `vehicle`
One scooter or e-bike and its **current** state. Location and status are maintained by the triggers.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `vehicle_id` | SERIAL | No | sequence | **PK** | Vehicle identifier | `4` |
| `provider_id` | integer | No | | **FK** → `provider` | Owning provider (Rule 1) | `2` |
| `type_id` | integer | No | | **FK** → `vehicle_type` | Scooter or e-bike (Rule 1) | `1` |
| `installed_battery_id` | integer | Yes | | **FK** → `battery`, **UNIQUE** | Battery currently fitted; NULL = none. UNIQUE makes this an optional 1:1 (Rule 6) | `4` |
| `operational_status` | varchar(30) | No | | CHECK in (`available`, `in_use`, `maintenance`, `relocating`, `retired`) | Current state; see status meanings below | `available` |
| `current_latitude` | numeric(9,6) | No | | Set by trip/relocation triggers | Where the vehicle is now (rack centre when parked) | `33.752800` |
| `current_longitude` | numeric(9,6) | No | | Set by trip/relocation triggers | | `-84.386100` |

### `battery`
A removable battery and its **current** charge and condition.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `battery_id` | SERIAL | No | sequence | **PK** | Battery identifier | `5` |
| `provider_id` | integer | No | | **FK** → `provider` | Owning provider | `1` |
| `charge_percentage` | integer | No | | CHECK 0–100 (Rule 6); updated by trip completion | Current charge, % | `100` |
| `service_status` | varchar(30) | No | | CHECK in (`serviceable`, `charging`, `damaged`, `retired`) | Only `serviceable` batteries can power a rental or be swapped in | `serviceable` |

### `rider`
A synthetic customer profile. The seed contains no real personal data.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `rider_id` | SERIAL | No | sequence | **PK** | Rider identifier | `1` |
| `name` | varchar(100) | No | | | Rider name (fictional) | `Jordan Vance` |
| `email_address` | varchar(150) | No | | **UNIQUE** (candidate key) | Login/contact email | `jvance99@example.edu` |

### `technician`
A provider's field staff member. They may only service their own provider's vehicles (Rule 10).

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `technician_id` | SERIAL | No | sequence | **PK** | Technician identifier | `3` |
| `provider_id` | integer | No | | **FK** → `provider` | Employer | `1` |
| `name` | varchar(100) | No | | | Name (fictional) | `Priya Natarajan` |
| `contact_information` | varchar(255) | No | | | Contact (fictional) | `p.natarajan@lime.example.com` |

---

## Events

### `trip`
One rental. A trip is `active` while being ridden (end fields NULL) and `completed` once it ends at a rack.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `trip_id` | SERIAL | No | sequence | **PK** | Trip identifier | `1` |
| `rider_id` | integer | No | | **FK** → `rider`; partial UNIQUE while active | Who rode | `10` |
| `vehicle_id` | integer | No | | **FK** → `vehicle`; partial UNIQUE while active | What was ridden | `4` |
| `start_parking_area_id` | integer | No | | **FK** → `parking_area` | Departure rack | `3` |
| `end_parking_area_id` | integer | Yes | | **FK** → `parking_area`; required to complete (trigger) | Arrival rack | `1` |
| `start_zone_id` | integer | No | | **FK** → `service_zone`; must equal start rack's zone, derived if omitted (trigger) | Departure zone (redundant, see 3NF note) | `3` |
| `end_zone_id` | integer | Yes | | **FK** → `service_zone`; set from end rack on completion (trigger) | Arrival zone (redundant) | `1` |
| `start_time` | timestamp | No | `CURRENT_TIMESTAMP` | | Departure time | `2026-11-16 08:20:00` |
| `end_time` | timestamp | Yes | | CHECK `end_time > start_time`; required to complete | Arrival time | `2026-11-16 08:26:33` |
| `start_latitude` | numeric(9,6) | No | | | Departure point | `33.757800` |
| `start_longitude` | numeric(9,6) | No | | | | `-84.382400` |
| `end_latitude` | numeric(9,6) | Yes | | Filled from end rack if NULL (trigger) | Arrival point | `33.752800` |
| `end_longitude` | numeric(9,6) | Yes | | Filled from end rack if NULL (trigger) | | `-84.386100` |
| `distance` | numeric(10,2) | Yes | | CHECK NULL or ≥ 0; required to complete | Trip length, km | `1.56` |
| `end_battery_charge` | integer | Yes | | CHECK NULL or 0–100 | Charge at drop-off; copied to the battery (trigger) | `84` |
| `trip_status` | varchar(20) | No | | CHECK in (`active`, `completed`, `cancelled`) | Lifecycle state | `completed` |

Duration is not stored. Reports compute it as `end_time - start_time`.

### `battery_swap`
One replacement of a vehicle's battery by a technician (FR5). The insert itself performs the swap (trigger).

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `swap_id` | SERIAL | No | sequence | **PK** | Swap identifier | `1` |
| `vehicle_id` | integer | No | | **FK** → `vehicle` | Vehicle serviced | `2` |
| `removed_battery_id` | integer | No | | **FK** → `battery`; must be the installed battery (trigger) | Battery taken out | `2` |
| `installed_battery_id` | integer | No | | **FK** → `battery`; CHECK ≠ removed; serviceable, same provider, not fitted elsewhere (trigger) | Battery put in | `13` |
| `technician_id` | integer | No | | **FK** → `technician`; same provider as vehicle (trigger) | Who did it | `1` |
| `replacement_timestamp` | timestamp | No | `CURRENT_TIMESTAMP` | | When | `2026-11-19 07:00:00` |

### `maintenance_ticket`
One reported fault on one vehicle (FR6). Two tickets on the same vehicle are separate rows.

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `ticket_id` | SERIAL | No | sequence | **PK** | Ticket identifier | `7` |
| `vehicle_id` | integer | No | | **FK** → `vehicle` | Affected vehicle | `9` |
| `technician_id` | integer | Yes | | **FK** → `technician`; same provider as vehicle (trigger) | Assigned technician; NULL while unassigned | `4` |
| `issue_description` | text | No | | | Reported fault | `Pedal-assist sensor fault` |
| `priority` | varchar(20) | No | | CHECK in (`low`, `medium`, `high`, `critical`) | Urgency | `critical` |
| `status` | varchar(20) | No | | CHECK in (`open`, `in_progress`, `closed`); `in_progress` needs a technician; `closed` needs technician, completion time and notes (Rule 9) | Lifecycle state | `in_progress` |
| `opening_time` | timestamp | No | `CURRENT_TIMESTAMP` | | When reported | `2026-11-22 18:00:00` |
| `completion_time` | timestamp | Yes | | Required when closed | When work finished | |
| `resolution_notes` | text | Yes | | Required when closed | What was done | |

### `relocation_task`
One move of a vehicle from one rack to another by a technician (FR7).

| Column | Type | Null | Default | Keys / rules | Meaning | Example |
|---|---|---|---|---|---|---|
| `task_id` | SERIAL | No | sequence | **PK** | Task identifier | `1` |
| `vehicle_id` | integer | No | | **FK** → `vehicle`; vehicle must not be on a trip (trigger) | Vehicle moved | `1` |
| `origin_area_id` | integer | No | | **FK** → `parking_area`; CHECK ≠ destination (Rule 11) | From rack | `2` |
| `destination_area_id` | integer | No | | **FK** → `parking_area` | To rack | `3` |
| `technician_id` | integer | Yes | | **FK** → `technician`; same provider as vehicle (trigger) | Who moves it | `1` |
| `status` | varchar(20) | No | | CHECK in (`pending`, `in_progress`, `completed`, `cancelled`) | Lifecycle state | `completed` |
| `creation_time` | timestamp | No | `CURRENT_TIMESTAMP` | | When created | `2026-11-17 06:30:00` |
| `completion_time` | timestamp | Yes | | | When finished | `2026-11-17 06:46:00` |

---

## Status values

| Column | Value | Meaning | Set by |
|---|---|---|---|
| `vehicle.operational_status` | `available` | Parked, no open ticket, battery ≥ 20%. **Rentable** if its battery is also `serviceable` (FR1 definition) | Trip completion, ticket closure, swap, relocation completion |
| | `in_use` | On an active trip | Trip start |
| | `maintenance` | Open ticket, or battery under 20% after a trip | Ticket open, trip completion |
| | `relocating` | A relocation task has been created | Relocation insert |
| | `retired` | Out of service; history kept | Manual only |
| `battery.service_status` | `serviceable` / `charging` / `damaged` / `retired` | Only `serviceable` can be rented or swapped in | Manual (the seed sets removed batteries to `charging`) |
| `trip.trip_status` | `active` → `completed` (or `cancelled`) | | Application |
| `maintenance_ticket.status` | `open` → `in_progress` → `closed` | | Application |
| `relocation_task.status` | `pending` / `in_progress` → `completed` (or `cancelled`) | | Application |

## Indexes (besides primary keys and UNIQUE constraints)

| Index | Table (columns) | Purpose |
|---|---|---|
| `idx_one_active_trip_per_rider` | `trip (rider_id) WHERE trip_status = 'active'`, **UNIQUE** | Rule 2: a rider has at most one active trip |
| `idx_one_active_trip_per_vehicle` | `trip (vehicle_id) WHERE trip_status = 'active'`, **UNIQUE** | Rule 2: a vehicle has at most one active trip |
| `idx_vehicle_status_provider_type` | `vehicle (operational_status, provider_id, type_id)` | FR1 vehicle search |
| `idx_battery_charge_status` | `battery (charge_percentage, service_status)` | FR4 low-battery report |
| `idx_trip_start_zone_time` | `trip (start_zone_id, start_time)` | FR8 / FR11 departures |
| `idx_trip_end_zone_time` | `trip (end_zone_id, end_time)` | FR11 arrivals |
| `idx_maint_status_priority` | `maintenance_ticket (status, priority)` | FR10 |

At seed size, the planner uses sequential scans for all reports (`docs/evidence/benchmark_e2091c3.md`).

## Trigger summary (`db/02_triggers.sql`)

| Trigger | When | What it enforces or does |
|---|---|---|
| `trg_before_trip_insert` | BEFORE INSERT on `trip` | Start zone must match the start rack (derived if omitted). Vehicle must be `available`, with no pending or in-progress relocation, and an installed `serviceable` battery at ≥ 20%. Locks the vehicle row (`FOR UPDATE`) and sets it `in_use`. |
| `trg_after_trip_complete` | AFTER UPDATE on `trip`, active → completed | Requires end rack, end time and distance. Sets end zone and coordinates from the rack and copies the end charge to the battery. Moves the vehicle to the rack and sets it `available`, or `maintenance` if the charge is < 20% or a ticket is open. |
| `trg_before_battery_swap` | BEFORE INSERT on `battery_swap` | The removed battery must be the installed one. The technician and new battery must belong to the vehicle's provider. The new battery must be `serviceable` and not fitted elsewhere. Installs it, and releases a `maintenance` vehicle if there is no open ticket and charge ≥ 20%. |
| `trg_maintenance_lifecycle` | AFTER INSERT OR UPDATE on `maintenance_ticket` | The technician must belong to the vehicle's provider. An open or in-progress ticket moves an `available` vehicle to `maintenance`. Closing the last ticket returns a `maintenance` vehicle to `available` if charge ≥ 20%. In-use and retired vehicles are left unchanged. |
| `trg_relocation_lifecycle` | BEFORE INSERT OR UPDATE on `relocation_task` | The technician must belong to the vehicle's provider. A vehicle on a trip can't be relocated. Insert sets the vehicle `relocating`. Completion moves it to the destination rack and sets `available` or `maintenance`. |

All 41 rule tests pass against these triggers (`docs/evidence/pytest_after_fix_8c4a957.txt`).

## Functional dependencies and normal form

Each table's surrogate ID determines all of its other columns. Where a natural candidate key exists, it does too:
`provider_name`, `type_name`, `zone_name` and `email_address`. No table has multivalued or repeating attributes (1NF).
Every key is a single column, so there are no partial dependencies (2NF).

**3NF exception, `trip`:** `start_parking_area_id → start_zone_id` and `end_parking_area_id → end_zone_id`,
because each rack belongs to one zone. A rack is not a key of `trip`, and the zone is a non-prime attribute, so these
are transitive dependencies. Current mitigation: the triggers derive and check both zones from the racks, so they
cannot disagree on insert or completion. Full fix (future work): drop both zone columns and join `parking_area` in the
reports. The trip coordinates are likewise the rack centres in the current data.

## Rules not enforced by the database (known limitations)

- **Battery/vehicle provider on direct writes.** A vehicle can be inserted, or its `installed_battery_id` updated, with another provider's battery. Only `battery_swap` checks the provider.
- **Later edits to trips.** An UPDATE can still change `start_zone_id` or `start_parking_area_id` on an existing trip. The zone check runs on insert only.
- **Completion times.** There is no check that `completion_time > opening_time` on tickets, or `completion_time > creation_time` on relocations.
- **Cancelled relocations.** Cancelling one does not reset the vehicle from `relocating`.
- **Vehicle position at trip start.** The trip's start rack is not checked against the vehicle's current location. The seed generator guarantees continuity itself.
- **"Rentable" in FR11.** FR11 counts vehicles with status `available` even if the battery is under 20% (vehicle 3 in the seed), while FR1 excludes them. The team still needs to agree on one definition.
- **No coordinate range checks**, and rack names are not unique.
