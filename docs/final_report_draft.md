# Atlanta E-Scooter and E-Bike Operations: Final Report (Draft)

CSC 6710 · Madhvi Kunwar Rana and Decordre Johnson · Draft of 30 November 2026

> Repository copy of the shared draft: https://claude.ai/artifact/1v5JmKh94yZKd8t7M8C6zM
> Edit the shared doc first, then refresh this file.

## 1. Introduction

We built a PostgreSQL database that tells shared e-scooter and e-bike operators near Georgia State University which vehicles can be rented, which need service, and where to move vehicles when supply and demand differ. One teammate's daily scooter commute motivated the question: is the nearest vehicle actually rentable, and does another zone need more vehicles?

The prototype keeps trips, fleet status, battery servicing, maintenance tickets and relocation tasks in one database. Triggers enforce the business rules, a FastAPI backend exposes eleven operations and reports (FR1–FR11), and a browser page drives the demo.

**Users.** Provider operations staff monitor availability and dispatch work. Technicians service their own provider's vehicles. An administrator reviews activity across providers. Synthetic riders stand in for customers.

**Scope.** Three designated racks in three service zones around campus, two providers (Lime and Bird) and two vehicle types. Real payments, live provider integrations and control of physical vehicles are out of scope. Provider restrictions are enforced as business rules in the database; the application does not implement user logins or per-role permissions.

## 2. Requirements and business rules

The system implements eleven functional requirements: seven operations that change data and four reports. The "Enforced by" column shows where each one lives, in the database (`db/02_triggers.sql`) or the API (`backend/app/main.py`).

| ID | Requirement | Enforced by |
| --- | --- | --- |
| FR1 | Search rentable vehicles by provider, type and zone, showing location and charge | API query |
| FR2 | Start a trip for an eligible rider and an available vehicle with a serviceable battery at ≥ 20%; block overlapping rentals | Trigger `trg_before_trip_insert` + partial unique indexes |
| FR3 | Complete a trip at a designated rack; record end time, distance and charge; update the vehicle | Trigger `trg_after_trip_complete` |
| FR4 | List vehicles below a charge threshold, lowest first, summarized by provider and zone | API query |
| FR5 | Record a valid battery replacement and re-evaluate availability | Trigger `trg_before_battery_swap` |
| FR6 | Create, assign, update and close maintenance tickets | Trigger `trg_maintenance_lifecycle` |
| FR7 | Create and complete relocation tasks between two different racks | Trigger `trg_relocation_lifecycle` |
| FR8 | Completed trips and average duration by start zone, date and hour | Report query |
| FR9 | Completed trips, total km and average duration by provider and vehicle type | Report query |
| FR10 | Unresolved tickets by provider and priority, ticket age, average repair time, repeat vehicles | Report queries (2) |
| FR11 | Departures vs arrivals by zone next to the current available fleet | Report query |

**Business rules.** The thirteen rules from the design report, condensed:

1. Each vehicle has one provider and one vehicle type.
2. A rider and a vehicle each have at most one active trip.
3. A rental needs an available vehicle and an installed, serviceable battery at 20% or more. The 20% threshold is a prototype assumption.
4. Starting a trip marks the vehicle in use. Completing it records the destination and re-evaluates location and status.
5. A completed trip ends after it starts and has a non-negative distance.
6. Charge stays within 0–100%. A battery is installed in at most one vehicle.
7. A swap removes the installed battery and installs a different, serviceable, uninstalled battery from the same provider.
8. Each rack belongs to one zone. Trips end at a designated rack.
9. A ticket concerns one vehicle. Work in progress needs a technician. Closing needs a technician, a completion time and notes.
10. Technicians only work on their own provider's vehicles. Maintenance and relocation make a vehicle unavailable.
11. A relocation has different origin and destination racks. A vehicle cannot be on a trip and a relocation at once.
12. A vehicle returns to service only when its charge and service state allow.
13. History is preserved: vehicles are retired, never deleted.

## 3. Database design

The schema has 12 relations in three groups, joined by 22 foreign keys, and is in 3NF except for one documented dependency in `trip`. The design report's ER diagram (with min–max participation) and the physical relational diagram are attached separately; the diagram below summarizes how the relations connect.

![Relational schema: 12 relations in 3 groups, arrows = foreign keys](images/schema_overview.png)

Each arrow names a foreign key; `trip` is highlighted as the central event, and its zone references are the 3NF exception discussed below.

**Relational mapping.** Each one-to-many relationship becomes a foreign key on the many side: a provider owns vehicles, batteries and technicians, and a zone contains racks. Trips resolve the many-to-many relationship between riders and vehicles and keep each rental's time and measurements. A battery swap names two batteries in two roles, removed and installed. The installed battery is a nullable, UNIQUE foreign key on `vehicle`, which gives an optional one-to-one link. Vehicle type is a shared lookup, so scooters and e-bikes live in one `vehicle` table rather than in subclass tables. There are no weak entities and no multivalued attributes.

**Keys and dependencies.** Every relation has a surrogate SERIAL primary key that determines all its other attributes. Four relations also have a natural candidate key, each declared UNIQUE: `provider_name`, `type_name`, `zone_name` and `rider.email_address`. All keys are single columns, so no partial dependencies exist (2NF). Attributes are atomic, with no repeating groups (1NF).

| Relation | Key → dependent attributes | Why it is 3NF |
| --- | --- | --- |
| provider, vehicle_type, service_zone | ID or unique name → the rest | Only key determinants |
| parking_area | ID → zone, name, coordinates | Zone details stay in service_zone |
| rider, technician | ID → name, contact (and provider) | Provider details stay in provider |
| vehicle | ID → provider, type, battery, status, location | Battery state stays in battery |
| battery | ID → provider, charge, status | Only key determinants |
| battery_swap, maintenance_ticket, relocation_task | ID → event attributes | Repeated events are separate rows |
| **trip** | ID → participants, racks, times, measurements | **Not strictly 3NF** (below) |

**The trip zone dependency.** Each rack belongs to exactly one zone, so `start_parking_area_id → start_zone_id` and `end_parking_area_id → end_zone_id` hold. A rack is not a key of `trip`, and the zone is a non-prime attribute, so these are transitive dependencies that violate 3NF. Our tests showed the risk was real: the original database accepted a trip whose zone did not match its starting rack (Section 6). We now derive and check both zones from the racks inside the triggers. The clean fix, removing both zone columns and joining `parking_area` in the reports, is listed as future work because it also changes the queries, API and indexes.

## 4. Implementation

The system runs as PostgreSQL 16 in Docker, a Python FastAPI backend and a single browser page; business rules live in the database, so every client gets the same checks.

| Layer | Technology | Files |
| --- | --- | --- |
| Database | PostgreSQL 16.16 (`postgres:16-alpine`) via Docker Compose | `docker-compose.yml`, `db/01_schema.sql`, `db/02_triggers.sql`, `db/seeds/03_seed_data.sql` |
| Backend | Python 3.12, FastAPI 0.115, psycopg 3.2, pydantic 2.9 | `backend/app/main.py`, `backend/app/db.py` |
| Interface | One HTML page served by FastAPI | `backend/app/static/index.html` |
| Tests | pytest 8.3 against a throwaway database | `backend/tests/` |
| Data tools | Standard-library Python scripts | `scripts/` |

**Database layer.** The schema defines primary and foreign keys, UNIQUE and CHECK constraints, and seven secondary indexes. Two of them are partial unique indexes that allow only one active trip per rider and per vehicle. Five triggers handle the state changes: trip start, trip completion, battery swap, maintenance lifecycle and relocation lifecycle. The trip-start trigger locks the vehicle row with `SELECT … FOR UPDATE`, so two sessions cannot rent the same vehicle at once.

**Backend.** `db.py` opens one connection per request, commits on success and rolls back on any error, so a rejected operation leaves no partial change. `main.py` exposes 17 routes: health and reference data, vehicle search, trip start and completion, battery swaps, ticket and relocation create and update, and the five report queries. Database errors return HTTP 400 with the trigger's message, for example `Trip blocked (Rule 3): Battery 3 is serviceable at 14 percent (minimum 20% required).`

**Interface.** The page at `http://127.0.0.1:8000/` shows the fleet, runs each operation and displays the reports. Interactive API documentation is at `/docs`.

**Running it.** `cp .env.example .env`, then `docker compose up -d` loads the schema, triggers and seed on an empty volume. In `backend/`, create a Python 3.12 virtual environment, run `pip install -r requirements.txt`, then `uvicorn app.main:app`. The pinned libraries do not install on Python 3.14.

## 5. Data

The dataset is a simulated week of campus operations, Monday 16 to Sunday 22 November 2026. Trip distances and durations come from real public trip records; everything else is simulated, and every row can be regenerated byte for byte.

**Source.** City of Chicago, [E-Scooter Trips – 2020](https://data.cityofchicago.org/Transportation/E-Scooter-Trips-2020/3rse-fbp6), downloaded on 26 November 2026 through the Socrata API. Atlanta publishes citywide dashboards but no trip-level records with distance and duration, while Chicago publishes trip-level data for the same two providers.

**Selection rule.**

1. Vendor is `lime` or `bird`.
2. Distance 300–2,500 m and duration 120–1,800 s.
3. Ordered by `trip_id`, first 60 rows per vendor.
4. Rows with an average speed outside 1.0–6.7 m/s (3.6–24 km/h) dropped.

This kept 113 rows (Lime 54 of 60, Bird 59 of 60). The seed uses 30 of them in file order: 13 Lime and 17 Bird. From each row we take only the distance (metres ÷ 1,000) and the duration, both from the same row. Chicago's times are rounded to the hour and its locations are neighbourhood centroids, so neither is used.

**Simulated.** Riders, vehicles, racks, timestamps, battery drain, tickets, relocations and swaps. All names and contacts are fictional (`example.com`, `example.edu`). The weekday schedule follows a housing-to-class pattern: two departures from University Commons between 08:00 and 09:00, then trips around 12:00, 15:30 and 17:00. Saturday has three trips and Sunday two.

**Assumptions.**

- Chicago 2020 has no e-bikes, so e-bike trips reuse Lime and Bird scooter measurements.
- Battery drain is 5% per km for scooters and 3.5% per km for e-bikes, rounded up.
- The racks are a few hundred metres apart, so source distances of 0.4–2.4 km stand for indirect campus rides.

**Loading.** `scripts/generate_seed.py` replays the events in time order against an in-memory copy of the trigger rules, so the database accepts every write. Each trip is inserted as active and then completed, so the triggers set the vehicle's location, battery and status. A direct insert of a completed trip would skip the completion trigger. The whole seed runs in one transaction.

| Table | Rows |
| --- | --- |
| rider | 13 |
| technician | 4 |
| vehicle | 10 (Lime 3 scooters + 2 e-bikes, Bird 3 scooters + 2 e-bikes) |
| battery | 15 |
| trip | 30, all completed |
| maintenance_ticket | 8 (5 closed, 3 unresolved) |
| relocation_task | 4 |
| battery_swap | 2 |

Reference tables hold 2 providers, 2 vehicle types, 3 zones and 3 racks.

**Checks after loading.** No vehicle or rider has overlapping trips. Every trip starts at the rack where the vehicle's previous trip or relocation left it. Every trip's rack and zone agree. All four provider × type combinations appear. Full provenance is in `data/README.md`, and `data/generated/trip_schedule.csv` maps each seed trip to its Chicago trip ID.

## 6. Evaluation

All 42 tests pass: 41 business-rule tests and one check that FR1 and FR11 agree on which vehicles are rentable. Testing exposed three trigger bugs and a review of the report results exposed a timezone bug; all four are fixed. Every report value below was checked by hand, and all five report queries run in under 0.2 ms.

### Report results (simulated week, 16–22 November 2026)

**FR8 demand.** University Commons is the morning hot spot: it had 2 departures between 08:00 and 09:00 on each weekday. Hand check, Monday: the trips took 393 s and 316 s, a mean of 5.91 minutes, and the report shows 5.91.

**FR9 usage.**

| Provider | Type | Trips | Total km | Avg minutes |
| --- | --- | --- | --- | --- |
| Bird GSU Fleet | e-scooter | 11 | 14.23 | 6.70 |
| Lime Atlanta | e-bike | 8 | 10.30 | 8.02 |
| Bird GSU Fleet | e-bike | 6 | 7.00 | 4.94 |
| Lime Atlanta | e-scooter | 5 | 8.65 | 11.03 |

Hand check: summing the 11 Bird scooter rows in `trip_schedule.csv` gives 14.23 km and a mean of 6.70 minutes.

**FR10 maintenance.** Three tickets are unresolved: one critical (Bird, opened 22 Nov 18:00, in progress), one medium (Lime) and one low (Lime). Closed repairs took 4.63 hours on average for Bird high-priority tickets and 6.00 hours for Lime medium. Lime low averaged 14.88 hours, which is (4.00 + 25.75) / 2 checked by hand. Vehicle 2, a Lime e-bike, is the repeat vehicle with 3 tickets.

**FR11 relocation.**

| Zone | Departures | Arrivals | Net flow | Available now |
| --- | --- | --- | --- | --- |
| Student Center & Rec Hub | 7 | 11 | +4 | 1 |
| Piedmont North & Commons | 12 | 8 | −4 | 2 |
| Central Core (Gilmer & Hurt Park) | 11 | 11 | 0 | 4 |

Vehicles drain from the housing zone toward the Student Center, so an operator should move vehicles back to University Commons before the morning peak. Central Core's 4 "available" includes vehicle 3 at 14%, which cannot actually be rented (Section 7).

### Business-rule tests

`backend/tests/test_rules.py` runs 41 tests against a throwaway database built from the real schema and triggers. Each test builds its own small fleet and is rolled back afterwards. Every rejected operation runs in a savepoint and is checked to leave no partial trip, battery, ticket or fleet change.

| Area | Tests | Examples |
| --- | --- | --- |
| Rental eligibility | 9 | 19% rejected and 20% accepted; missing or unserviceable battery; vehicle not available |
| Overlapping rentals | 3 | Second rider on a vehicle in use; rider starting a second trip; two live sessions racing for one vehicle |
| Trip completion | 8 | Location, charge and status update; end before start; negative distance; no rack; zone vs rack |
| Technician vs provider | 3 | Ticket, relocation and swap with the wrong provider's technician |
| Battery swap | 6 | Valid swap restores availability; wrong removed battery; spare installed elsewhere; other provider; damaged |
| Maintenance and relocation | 12 | Open ticket blocks rental; last ticket releases; ticket closure vs active and retired vehicles; relocation moves vehicle |

The concurrency test uses two real connections. Session A starts a trip without committing. Session B's request waits on A's row lock, and after A commits, B is rejected with `currently in_use`; exactly one active trip exists.

### Bugs found and fixed

| Found by | Problem | Fix |
| --- | --- | --- |
| Test | Closing a ticket set a vehicle on an active trip to available, so it could be rented twice | Ticket closure releases only vehicles in `maintenance` |
| Test | Closing a ticket brought a retired vehicle back into service | Same fix |
| Test | A trip could be saved with a start zone that did not contain its start rack | Trip-start trigger derives the zone and rejects a mismatch |
| Report check | The database ran in UTC while stored times are local, so ticket ages read 5 hours high and live trips were stamped 5 hours ahead | Server timezone set to America/New_York |

The first run had 36 passes and 3 failures; after the fixes, 41 of 41 pass. A 42nd test, added with the FR11 change, checks that FR1 and FR11 agree on which vehicles are rentable; all 42 pass. Both outputs are saved in `docs/evidence/` with their commit hashes. One further first-run failure was an error in a test: it expected the wrong error message for swapping a battery with itself. The database had rejected the swap correctly, so the test was corrected.

### Query performance

Each report SELECT from `db/queries.sql` was run unchanged: `ANALYZE`, one warm-up, then five runs of `EXPLAIN (ANALYZE, BUFFERS)` on PostgreSQL 16.16.

| Report | Rows | Plan | Median execution |
| --- | --- | --- | --- |
| FR8 | 25 | Seq Scan on trip, service_zone | 0.069 ms |
| FR9 | 4 | Seq Scan on trip, vehicle, provider, vehicle_type | 0.096 ms |
| FR10 summary | 4 | Seq Scan on maintenance_ticket, vehicle, provider | 0.050 ms |
| FR10 repeat vehicles | 1 | Seq Scan on maintenance_ticket, vehicle, provider | 0.050 ms |
| FR11 | 3 | Seq Scan on trip, vehicle, battery, parking_area, service_zone | 0.151 ms |

With 30 trips every table fits in one or two pages, so the planner correctly prefers sequential scans and no index was used; we claim no index speed-up. FR8 also filters on `start_time` alone, while `idx_trip_start_zone_time` leads with `start_zone_id`, so that index would be a poor fit even on a large table.

## 7. Limitations and future work

The largest open issue is the redundant zone columns in `trip`; the rest are rules the database does not yet enforce. (FR1 and FR11 used to disagree on what "rentable" means; FR11 now uses the FR1 rule, covered by `backend/tests/test_reports.py`.)

| Limitation | Effect | Future work |
| --- | --- | --- |
| `trip` stores zone IDs that its racks already determine | Not strictly 3NF; an UPDATE could still change a zone after the trip starts | Drop both zone columns and join `parking_area` in the reports |
| FR11 counts any vehicle with status `available`; FR1 also requires a serviceable battery at ≥ 20% | Vehicle 3 (14%) counts as available in FR11 but is never offered for rent | Agree on one definition and use it in both queries *(team decision pending)* |
| FR8, FR9 and FR11 API endpoints report over all history; the SQL in `queries.sql` uses a fixed date window | The demo page cannot choose a reporting period | Add start and end date parameters, as a half-open interval |
| A vehicle can be given another provider's battery by a direct INSERT or UPDATE on `vehicle` | Only battery swaps check the provider (confirmed with a rolled-back insert) | Add a trigger or composite foreign key on `vehicle` |
| Ticket and relocation completion times are not checked against their start times | Negative repair times are possible | Add CHECK constraints |
| Cancelling a relocation leaves the vehicle `relocating` | The vehicle stays unrentable | Handle the cancel transition in the trigger |
| A trip's start rack is not checked against the vehicle's location | A trip could begin at the wrong rack | The seed generator guarantees continuity itself; a trigger could too |
| No logins or per-role permissions | Any client can call any operation | Add authentication and role checks |
| Indexes untested at scale | Benchmarks at 30 trips show no index use | Re-run the benchmark on a large generated dataset |
| Simulated data | Results describe the simulated fleet, not real GSU riders | Use provider or city data for Atlanta if it becomes available |

## 8. AI-assisted development reflection

AI tools sped up diagramming, data generation and testing, but every output was checked against the running database, and several were wrong until checked. Answers marked *[to confirm]* need input from both partners before submission.

1. **Which tools did we use, and for what?** Gemini generated and revised the ER diagram during design (recorded in the design report). Madhvi used ChatGPT to explore public data sources and plan the work. She then used Claude Code to set up the environment, fix the seed, write the data generator, tests and benchmark script, and draft the documentation. *[to confirm: the tools Decordre used for the schema, triggers, backend and interface.]*
2. **Most useful suggestion, and how we verified it.** Writing database tests that check every rejected operation leaves no partial change. They exposed three real trigger bugs. We verified by re-running the suite after each fix: 36 of 39 passed before and 41 of 41 after. *[to confirm: both partners agree this is the example.]*
3. **What was incorrect, incomplete or misleading?**
    - The design-stage ER renderings omitted coordinates and participation labels.
    - Early advice was to reuse the starter inserts before checking their columns against the schema; the first load failed on `contact_email`.
    - One generated test expected the wrong error message.
    - Three example values in the first draft of the data dictionary were written from memory and were wrong.
    - The first version of the benchmark script extracted the wrong SQL.
4. **How did AI change the workflow?** Diagramming moved from drawing by hand to generating a draft, critiquing it and refining it. For implementation, the generator turned seed data from hand-typed INSERTs into a script that is replayed and checked automatically. Changing the dataset now means editing a rule, not 100 rows.
5. **What needed the most human judgment?** Deciding what makes a vehicle "rentable". FR11 first counted every vehicle marked `available`, including one with a 14% battery that FR1 and the trip trigger reject. We chose one rule (serviceable battery at 20% or more, status `available`), applied it to FR11, and added a test that fails if the two reports disagree. The campus assumptions (battery drain, e-bike measurements, route lengths) were also human decisions.
6. **How did we establish correctness?**
    - A clean load on an empty database.
    - Row counts and consistency queries: no overlapping trips, location continuity, and rack and zone agreement.
    - Report values recomputed by hand.
    - 41 automated tests against the real triggers.
    - Every example value in the dictionary queried from the database.
7. **How did we monitor token use and context limits?** *[to fill in from each partner's actual practice: whether usage was tracked, whether a limit was reached, and what was kept in context. If usage was not tracked, say so.]*
8. **Did AI improve quality, correctness or efficiency?** Yes, measurably for correctness. AI-written tests found three trigger defects, and an AI-assisted check of report values found a fourth, the server timezone. All four are now fixed, and the three trigger fixes are covered by tests.
9. **When did we accept, modify or reject AI output?**
    - We rejected ER renderings that were missing links and cardinalities.
    - We modified the generated test that expected the wrong message: the database was right and the test was changed.
    - We accepted the trigger fixes only after the full suite passed and the seed still loaded unchanged.
10. **How could AI help with maintenance, and what must stay under human control?** AI can draft migration scripts (such as removing the zone columns), regression tests and documentation. Humans must still verify that dependencies are preserved, that history survives a migration, that the data sources are what they claim to be, and that state transitions behave correctly on a test database before anything reaches `main`.

## 9. Workload, changelog and submission

Decordre built the database, backend and interface (22–23 November); Madhvi built the dataset, tests, fixes, benchmarks and documentation (26–30 November). Both partners must review this split before submission.

| Partner | Design stage | Implementation stage |
| --- | --- | --- |
| Decordre Johnson | ER model and diagram; design-stage AI reflection | Docker setup, schema, triggers, FR1–FR11 queries, FastAPI backend, demo page, starter seed |
| Madhvi Kunwar Rana | Introduction, requirements, workload statement | Seed fix and generated dataset, 41 rule tests, trigger and timezone fixes, benchmarks, data dictionary, report draft; FR6–FR11 in the demo video |

### Changelog (newest first)

| Date | Commit | Author | Change |
| --- | --- | --- | --- |
| 30 Nov | `6f97794` | Madhvi | Database server runs in America/New_York, so ticket ages and live trip times are correct |
| 30 Nov | `71247da` | Madhvi | Data dictionary generated from the live schema |
| 30 Nov | `1473d22` | Madhvi | Report benchmark script and results |
| 30 Nov | `8c4a957` | Madhvi | Trigger fixes: ticket closure no longer releases in-use or retired vehicles; trip start zone must match its rack |
| 30 Nov | `a764cfe` | Madhvi | 39 business-rule tests (36 passed, 3 failed before the fixes) |
| 26 Nov | `bbc795d` | Madhvi | Reproducible simulated week generated from Chicago 2020 trip measurements |
| 26 Nov | `707b355` | Madhvi | Starter seed aligned with the schema; trips loaded through the triggers |
| 23 Nov | `9d304e7` | Decordre | FastAPI backend, demo page, starter seed |
| 22 Nov | `e3983b2` | Decordre | Schema, triggers, FR1–FR11 queries, README |
| 22 Nov | `95e072b` | Decordre | Docker Compose setup and init scripts |

Madhvi's commits are on branch `partner/seed-and-ops` and have not yet been merged into `main`. Documentation-only commits are omitted from the table. *[Add any changes made after instructor feedback on the design report.]*

### Before submitting (due 3 December 2026)

- [ ] Decordre reviews and merges `partner/seed-and-ops`, including the trigger and timezone changes
- [x] Agree on one definition of "rentable" and update FR1 or FR11 to match (FR11 now uses the FR1 rule, commit `4b9b4cc`)
- [ ] Attach the final ER and relational diagrams and check they match the SQL
- [ ] Fill in the *[to confirm]* answers in Section 8 and both partners' AI log entries
- [ ] Package the `SQL/` folder: `create.sql` (schema and triggers), `insert.sql` (seed), `queries.sql`, `ai_debug_notes.md`
- [ ] Package the `Code/` folder with a complete README, and test it from a fresh clone
- [ ] Add GUI and database screenshots
- [ ] Record the video (under 10 minutes, faces visible), test the link and paste it here: *[video URL]*
- [ ] Name the archive `Rana_Johnson.zip` and confirm it contains no `.env` or credentials

### Evidence in the repository

- `docs/evidence/pytest_before_fix_a764cfe.txt` and `pytest_after_fix_8c4a957.txt`: test runs before and after the fixes
- `docs/evidence/benchmark_4b9b4cc.md`: query plans and timings
- `docs/data_dictionary.md`: full data dictionary
- `data/README.md`: data provenance
- `docs/madhvi_work_log.md`: step-by-step work log and presentation Q&A
