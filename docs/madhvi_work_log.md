# Madhvi's work log and presentation prep

Running record of my part of the CSC 6710 project (seed data, rule tests, benchmarks,
data dictionary, report draft, FR6–FR11 demo). Branch: `partner/seed-and-ops`.
Work was done with Claude Code (an AI coding assistant) running commands on my Mac;
every result below was checked against the live database. See section 3 for the AI-use details.

**Deadlines:** Decordre's internal deadline is Dec 1. Course submission and presentation are Dec 3, 2026.

---

## 1. Steps completed

### Step 1: Environment setup (Nov 26)
- Cloned `Decordre/urban-micromobility-db` (main at `9d304e7`) and created branch `partner/seed-and-ops`.
- Installed Docker Desktop (`brew install --cask docker-desktop`) and started PostgreSQL 16 with `docker compose up -d`.
- **First load failed.** `03_seed_data.sql` stopped at line 8 with `column "contact_email" of relation "provider" does not exist`.
  The schema and trigger files loaded fine.
- Backend: the pinned libraries (pydantic 2.9, psycopg 3.2.3) don't install on Python 3.14, so I made the
  virtual environment with **Python 3.12.8**. The API and demo page run at http://127.0.0.1:8000.

### Step 2: Fixed the starter seed (commit `707b355`, Nov 26)
- The starter inserts used columns that don't exist in the schema: `contact_email`, `support_phone`,
  `serial_number`, `max_speed_kmh`, `full_name`, `max_capacity` and others. I rewrote every insert to match `01_schema.sql`.
- Replaced real company email domains with fictional `example.com` contacts.
- **Trips must go through the triggers.** Inserting a trip already marked `completed` skips the completion trigger,
  so the vehicle's location, battery and status are never updated. Each trip is now inserted `active` and then
  updated to `completed`.
- Result: a clean load on a fresh database. All reports returned rows, and I checked trip durations of 12, 18 and 15 minutes by hand.

### Step 3: Generated the dataset (commit `bbc795d`, Nov 26)
- **Method:** take real trip measurements from a public dataset and replay them as a simulated campus week, Mon Nov 16 to Sun Nov 22, 2026.
- **Source:** City of Chicago *E-Scooter Trips 2020*, Lime and Bird rows only. Filter: 300–2500 m, 2–30 min, speed 3.6–24 km/h,
  first 60 rows per vendor by `trip_id`. That kept **113 rows** (Lime 54, Bird 59). The seed uses 30 of them (Lime 13, Bird 17).
- **Real values:** distance and duration only, taken from the same Chicago row. **Simulated values:** riders, vehicles, racks,
  times, battery drain, tickets, relocations and swaps.
- **Scripts:** `scripts/fetch_source_sample.py` downloads the sample and `scripts/generate_seed.py` writes the seed SQL.
  Re-running the generator produces a byte-identical file.
- **Final data:**
  - 13 riders, 4 technicians, 10 vehicles (both providers × both types), 15 batteries
  - 30 completed trips
  - 8 tickets: 5 closed and 3 open (low, medium, critical); vehicle 2 has 3 tickets
  - 4 relocations, 2 battery swaps
- **Checks after loading:**
  - no overlapping trips per vehicle or rider
  - every trip starts where the vehicle was last left
  - every trip's rack and zone agree
  - FR8 hand check: University Commons on Mon 8 a.m. had 2 trips (393 s and 316 s), a mean of 5.91 min, which matches the report.
- Full provenance is in `data/README.md`. Each trip's Chicago source ID is listed in `data/generated/trip_schedule.csv`.

### Step 4: Business-rule tests (commit `a764cfe`, Nov 30)
- `backend/tests/test_rules.py` has **39 tests** that run against a throwaway database built from the real schema and triggers.
  Each test is rolled back. Every rejected operation is also checked to leave no partial change behind.
- Covered:
  - the 19% vs 20% battery rule
  - missing or unserviceable batteries
  - two riders on one vehicle, and one rider on two vehicles
  - **a real two-connection race** for one vehicle
  - trip completion
  - technician vs provider
  - battery swaps
  - tickets
  - relocations
- **First run: 36 passed, 3 failed.** The 3 failures are real database issues:
  1. Closing a maintenance ticket sets a vehicle that is **on an active trip** to `available`.
  2. Closing a ticket brings a **retired** vehicle back to `available`.
  3. A trip can be saved with a `start_zone_id` that **doesn't match** its starting rack's zone. This is the 3NF issue showing up as a real data error.
- One other test failed at first because of my own mistake: I expected the wrong error message for "swap a battery with itself".
  The database rejected it correctly, so I fixed the test.
- Evidence: `docs/evidence/pytest_before_fix_a764cfe.txt` (PostgreSQL 16.16).

### Step 5: Fixed the 3 trigger bugs (commit `8c4a957`, Nov 30)
All changes are in `db/02_triggers.sql`.
- **Ticket closure:** closing the last open ticket now releases a vehicle only if its status is `maintenance`.
  A vehicle on a trip stays `in_use`, and it is released by trip completion. A retired vehicle stays `retired`.
- **Start zone (Rule 8):** the trip start trigger now rejects a `start_zone_id` that doesn't match the start rack's
  zone, and fills in the zone itself when it's left out. This is a guard, not the full 3NF fix. The redundant
  column is still in `trip`, and an UPDATE could still change it. Dropping the zone columns is the clean solution,
  noted as a limitation and future work.
- Added 2 tests: the derived zone, and "a ticket still open when the trip ends keeps the vehicle in maintenance".
- **Result: 41 passed, 0 failed.** Evidence: `docs/evidence/pytest_after_fix_8c4a957.txt`.
- Rebuilt the demo database with the new triggers. The seed loads with no errors, the fleet's final state is
  unchanged, and the API returns HTTP 200.
- **Tell Decordre:** these changes touch the trigger file he wrote. They need review before merging to `main`.

### Step 6: Benchmarked the report queries (Nov 30)
- `scripts/benchmark_reports.py` pulls the FR8, FR9, FR10, FR10b and FR11 SELECTs out of `db/queries.sql` unchanged.
  It never runs the whole file, because earlier sections change data.
- For each query it runs `ANALYZE`, a warm-up, then 5 runs of `EXPLAIN (ANALYZE, BUFFERS)`.
- Server: PostgreSQL 16.16 on Docker (arm64). Date window as written in the file: 2026-11-01 to 2026-12-03.

| Report | Rows | Scans | Median execution |
|---|---|---|---|
| FR8 demand | 25 | Seq Scan on trip, service_zone | 0.069 ms |
| FR9 usage | 4 | Seq Scan on trip, vehicle, provider, vehicle_type | 0.096 ms |
| FR10 summary | 4 | Seq Scan on maintenance_ticket, vehicle, provider | 0.050 ms |
| FR10b repeat vehicles | 1 | Seq Scan on maintenance_ticket, vehicle, provider | 0.050 ms |
| FR11 relocation | 3 | Seq Scan on trip, vehicle, battery, parking_area, service_zone | 0.151 ms |

- **What this means:** at this size (30 trips, 10 vehicles) every table fits in one or two pages, so PostgreSQL
  correctly chooses sequential scans. None of our indexes was used, and **we make no speed-up claim**.
- Full plans: `docs/evidence/benchmark_4b9b4cc.md` (re-run after the FR11 change; the first run is `benchmark_e2091c3.md`).

### Step 7: Data dictionary (Nov 30)
- `docs/data_dictionary.md` is built from the live database catalog, not copied from the design draft. It covers:
  - all 12 tables: type, nullability, default, keys and rules, meaning, and a real example value from the seed
  - status meanings, the indexes, a trigger summary and the 3NF note
  - **rules the database does not enforce**
- Every example value was checked against the database. Three I had written from memory were wrong and were corrected
  (a distance, a charge and a time).
- New limitation, confirmed by a rolled-back insert: a Lime vehicle can be given a Bird battery by a direct INSERT or
  UPDATE on `vehicle`. Only the swap trigger checks the battery's provider.

### Step 8: Timezone fix and final report draft (Nov 30)
- **New bug found while checking FR10:** the database clock ran on UTC, but every stored time is Atlanta local time.
  Ticket ages read 5 hours too high, and trips started live in the demo would be stamped 5 hours ahead.
  - Fix (commit `6f97794`): `docker-compose.yml` now starts PostgreSQL with `timezone=America/New_York`.
  - Verified: ticket 7's age is 190.09 h, which matches by hand (Nov 22 18:00 → Nov 30 16:05). The data is unchanged and all 41 tests still pass.
- **Final report draft** has 9 sections plus a schema diagram:
  - shared doc: https://claude.ai/artifact/1v5JmKh94yZKd8t7M8C6zM
  - repo copy: `docs/final_report_draft.md`, with the diagram at `docs/images/schema_overview.png`
  - Answers marked *[to confirm]* need input from you and Decordre.
- Fact checks while writing:
  - The foreign-key count is 22. I had first written 21 and corrected it after querying the database.
  - The quoted API error message was reproduced live with a rejected rental of vehicle 3.

### Step 9: Interactive demo page (Nov 30)
- `docs/project_demo.html` is one self-contained page with four parts:
  - a 22-chapter numbered walkthrough that plays like a video, about 4 minutes, following the course's demo-video order (§9)
  - all 28 course requirements with honest statuses (10 done, 14 partly done, 4 to do)
  - FR1–FR11, each linked to its chapter
  - live checks against the running API, and links to the report
- **Evidence is real:**
  - `scripts/capture_demo_data.py` reads the database.
  - FR2, FR3, FR5, FR6 and FR7 are executed for real inside one transaction that is rolled back. Table counts and vehicle states are checked identical afterwards.
  - The script then inlines the results into the page. Re-run it after any data change.
- The walkthrough is a **rehearsal script, not the graded video**. The course video must show the presenter's face and the live app.

### Step 10: One definition of "rentable" (commit `4b9b4cc`, Dec 1)
- **Problem:** FR11 counted every vehicle with status `available` as "available now", including vehicle 3 with a
  14% battery. FR1 and the trip trigger both reject it, so the two reports disagreed (FR11: 7, FR1: 6).
- **Rule we chose:** a vehicle is rentable if its status is `available` and its battery is `serviceable` with
  at least 20% charge. That is the rule the trip trigger already enforces.
- **Change:** FR11's `available_now` step now applies that rule, in `db/queries.sql` and in `backend/app/main.py`.
- **Test:** `backend/tests/test_reports.py` runs FR1 and FR11 straight from `queries.sql` with four vehicles
  (rentable, 14% battery, charging battery, in maintenance). It failed on the old query and passes now. 42/42 pass
  (`docs/evidence/pytest_rentable_fix_4b9b4cc.txt`).
- **Live result:** Central Core's count went from 4 to 3; the zones now total 6, the same as FR1.
- Benchmarks and the demo page evidence were re-captured afterwards (`docs/evidence/benchmark_4b9b4cc.md`).
  FR11 now takes about 0.15 ms because it also reads the battery table.

### Still to do
- [x] Decide what counts as "rentable". Done in Step 10: FR11 now uses the FR1 rule.
- [x] Final data dictionary in `docs/data_dictionary.md`.
- [x] Final report draft (fill in the *[to confirm]* answers with Decordre).
- [ ] Send Decordre the review message (drafted in chat, Nov 30).
- [ ] Record my video segment: FR6–FR11 plus one rejected transaction (about 5 min).

---

## 2. Questions likely in the presentation, with answers

### Project and design
**What problem does the project solve?**
Operators need to know which vehicles can be rented, which need service, and where to move vehicles when one
area runs short. We store trips, fleet state, batteries, maintenance and relocations in one PostgreSQL database.

**Why 12 tables?**
- **Reference data:** provider, vehicle_type, service_zone, parking_area.
- **Assets and people:** vehicle, battery, rider, technician.
- **Events:** trip, battery_swap, maintenance_ticket, relocation_task.

Each event table records something that happens many times, so history is kept instead of overwritten.

**How is a vehicle's battery modelled?**
`vehicle.installed_battery_id` is a nullable foreign key with a UNIQUE constraint. That makes it an optional
one-to-one link: a vehicle has at most one battery, and a battery sits in at most one vehicle.

**Is the design in 3NF?**
Mostly. The known exception is `trip`. It stores the start and end rack *and* the zone, but each rack belongs to
exactly one zone, so `parking_area_id → zone_id` is a transitive dependency. Our tests show the result:
the database accepted a trip whose zone didn't match its rack. The clean fix is to drop the zone columns from
`trip` and get the zone by joining `parking_area`.

### Business rules and triggers
**How do you stop someone renting a vehicle with a low battery?**
A BEFORE INSERT trigger on `trip` checks that the vehicle is `available`, has an installed battery, and that
battery is `serviceable` with at least 20% charge. Otherwise it raises an error and nothing is saved.
Tested: 19% is rejected and 20% is allowed.

**What if two people try to rent the same scooter at the same moment?**
The trigger locks the vehicle row with `SELECT ... FOR UPDATE`. The second session waits until the first
commits, then sees the vehicle as `in_use` and is rejected. The partial unique index
`idx_one_active_trip_per_vehicle` is a second safety net. We tested this with two real connections.

**Can one rider have two trips at once?**
No. The partial unique index `idx_one_active_trip_per_rider` (on `rider_id WHERE trip_status = 'active'`)
rejects it. The test also confirms the second vehicle's status change is rolled back.

**What happens when a trip ends?**
An AFTER UPDATE trigger requires an end rack, end time and distance. It then:
- fills in the end zone and coordinates from the rack
- updates the battery charge
- moves the vehicle to the rack
- sets the vehicle to `available`, or to `maintenance` if the charge is under 20% or a ticket is open.

**How do you prevent a technician working on another company's vehicle?**
The ticket, relocation and swap triggers compare the technician's provider with the vehicle's provider and
reject a mismatch. All three are tested.

### Data
**Is your data real?**
It is a simulation built on real measurements. Trip distances and durations come from Chicago's public 2020
e-scooter data, using Lime and Bird rows. The campus racks, riders, times and service events are simulated.
Every trip records its Chicago source ID.

**Why Chicago and not Atlanta?**
Atlanta publishes citywide dashboards, not trip-level records with distance and duration. Chicago publishes
trip-level data for the same two companies.

**How did you choose which rows to use?**
A fixed filter:
- Lime or Bird
- 300–2500 m
- 2–30 minutes
- ordered by trip ID, 60 per company
- drop rides slower than 3.6 km/h or faster than 24 km/h

That left 113 rows. Anyone can re-run `fetch_source_sample.py` and get the same set.

**Can someone rebuild the same database?**
Yes. `generate_seed.py` is deterministic, with a fixed random seed of 6710 and no "now" timestamps. Running it
twice produces an identical file, and `docker compose up` on an empty volume loads it.

**What assumptions did you make?**
- E-bike trips reuse scooter measurements, because Chicago 2020 has no e-bikes.
- Battery drain is 5%/km for scooters and 3.5%/km for e-bikes.
- Source distances of 0.4–2.4 km stand for indirect rides between racks that are a few hundred metres apart.

**Why load trips as active and then completed?**
That is the only way the completion trigger runs. Inserting a completed row directly would leave the vehicle's
location, battery and status wrong.

### Reports (FR8–FR11)
**What does FR8 show?** Completed trips and average duration by start zone, date and hour. Example: University
Commons had 2 departures every weekday 8–9 a.m. (the housing-to-class peak).

**What does FR9 show?** Trip counts, total km and average duration by provider and vehicle type. For example,
Bird scooters made 11 trips covering 14.23 km.

**What does FR10 show?** Unresolved tickets by provider and priority, how long they have been open, average
repair time, and vehicles with repeated tickets (vehicle 2 has 3).

**What does FR11 show and how would an operator use it?** Departures minus arrivals per zone over the week,
next to the current available fleet. University Commons was −4: more vehicles left than arrived. Student Center
was +4. So staff should move vehicles from Student Center back to Commons before the morning peak.

**Any weakness in the reports?** We fixed one: FR11 used to count vehicle 3 (14% battery) as available while FR1
hid it. Now both use one rule (status `available`, serviceable battery at 20% or more), and a test checks they agree. Still open: the
FR8, FR9 and FR11 API endpoints currently report over all history rather than a selected date range.

### Testing and quality
**How did you test correctness?**
- 39 automated pytest tests against a real PostgreSQL test database.
- Every rejected operation is checked to leave no partial change.
- Report values were checked by hand.
- Data-quality queries after loading: overlaps, location continuity, rack/zone agreement.

**Did testing find anything?**
Yes. The first run had 36 passes and 3 failures, all real issues:
- closing a ticket makes an in-use vehicle available
- closing a ticket makes a retired vehicle available
- a trip's zone can disagree with its rack

We fixed the triggers and re-ran: **41 of 41 passed**. Both runs are saved in `docs/evidence/`.

**Walk us through one bug.**
Rider A is on scooter 5 and reports a problem, so a ticket opens. A technician closes the ticket while the
ride is still going. The old trigger set the scooter to `available`, so rider B could have tried to rent a
scooter that was still out on a trip. Now, closing a ticket only releases a vehicle that is in `maintenance`.

**Is the 3NF problem fully solved?**
No, it's guarded. The trigger now rejects a trip whose zone doesn't match its rack. The proper fix is to remove
the zone columns from `trip` and join `parking_area` instead. That touches the queries, API and indexes, so we
list it as future work.

**Which rules does the database NOT enforce?**
Being upfront about these scores better than being caught out:
- A vehicle can be given another provider's battery by a direct insert. Only swaps check the provider.
- A trip's zone is checked only when the trip starts, not on later edits.
- Ticket and relocation completion times aren't checked against their start times.
- Cancelling a relocation doesn't reset the vehicle's status.

The full list is at the end of `docs/data_dictionary.md`.

**You mentioned a timezone bug. What was it?**
We store times as Atlanta local time, but the database server's clock was on UTC. FR10 computes "how long has
this ticket been open" as *now minus opening time*, so every age came out 5 hours too high. Also, a trip started
from the demo page would have been stamped 5 hours ahead, which puts it in the wrong hour in FR8. We found it
by checking a report number by hand, and fixed it by setting the server's timezone to America/New_York.

### Performance
**How fast are the reports?**
All five run in about 0.1 ms or less on our dataset, measured with `EXPLAIN (ANALYZE, BUFFERS)`, median of 5 runs.

**Did your indexes help?**
Not at this size, and we don't claim they did. With 30 trips the planner picks sequential scans, because reading one
small page is cheaper than going through an index. The indexes (for example `idx_trip_start_zone_time`) are there
for a real fleet with millions of trips. We didn't test that scale, so it's listed as a limitation.

**Why didn't FR8 use `idx_trip_start_zone_time`?**
Two reasons. The table is tiny. Also, FR8 filters only on `start_time`, while that index leads with
`start_zone_id`. A query that filters by time alone can't use it efficiently even on a large table. An index
on `start_time` alone would suit FR8 better. Saying this shows you read the plan, not just the timing.

### AI use
**How did you use AI?**
ChatGPT helped explore data sources and plan the work. Claude Code ran setup, fixed the seed, wrote the
generator and tests, and checked results against the database.

**What did AI get wrong or what needed checking?**
- The pinned packages failed on Python 3.14, so we switched to 3.12.
- One AI-written test expected the wrong error message. The database's behaviour was correct, so the test was fixed.
- The original plan copied the starter inserts before checking their column names against the schema.

**How did you verify AI output?**
Every step was checked against the running database: a clean load, row counts, consistency queries,
hand-calculated report values and the test results. Nothing was accepted just because the script ran.

---

## 3. AI usage log entries (for the final report)

| Date | Tool | Task | What happened | Accepted / changed / rejected | How verified |
|---|---|---|---|---|---|
| Nov 26 | Claude Code | Docker setup | Install needed my Mac password, so I ran the command myself | Accepted | `docker info` showed server 29.9.3 |
| Nov 26 | Claude Code | Fix seed SQL | Rewrote inserts to match the schema; trips loaded through triggers | Accepted | Fresh-volume load, no errors; row counts |
| Nov 26 | Claude Code | Python env | Python 3.14 couldn't install the pinned libraries; used 3.12.8 | Changed approach | Server ran; all endpoints returned HTTP 200 |
| Nov 26 | Claude Code | Dataset generator | Chicago sample + simulated week | Accepted | Consistency queries; FR8 hand check 5.91 min |
| Nov 30 | Claude Code | Rule tests | 39 tests; one wrong expected message was fixed | Changed (1 test) | 36 pass / 3 real failures |
| Nov 30 | Claude Code | Benchmark script | First version's regex grabbed the wrong SQL (syntax error at `ORDER`); fixed | Changed | Re-run; row counts match the API reports |
| Nov 30 | Claude Code | Data dictionary | 3 example values written from memory were wrong | Corrected | Each example checked by query; limitation proven with rolled-back insert |
| Nov 30 | Claude Code | Timezone fix | Found by hand-checking an FR10 age against the clock | Accepted | Age matches by hand; 41/41 pass; data unchanged |
| Nov 30 | Claude Code | Report draft | One overclaim in reflection Q8 and a wrong FK count (21) were corrected | Corrected | Each number re-queried; error message reproduced live |
| Nov 30 | Claude Code | Trigger fixes | Guarded ticket closure; enforced start zone = rack zone | Accepted (guard, not full 3NF fix) | 41/41 pass; fresh seed load; API 200 |
