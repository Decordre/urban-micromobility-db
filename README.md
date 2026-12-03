Yes—the entire Markdown content inside that block is meant to be your `README.md` file itself (without the outer `Markdown` / `Bash` / `PowerShell` chat labels you pasted in).

Here is the clean, copy-and-paste-ready `README.md` text with properly closed code fences so you can paste it straight into `README.md`:

```markdown
# Atlanta E-Scooter & E-Bike Operations (CSC 6710)

A full-stack relational database and FastAPI prototype for managing shared electric scooters and e-bikes across Georgia State University (GSU) service zones and downtown Atlanta. Built on a 12-table 3NF PostgreSQL 16 schema with PL/pgSQL triggers, analytical reporting endpoints, and a browser operations console (`backend/app/static/index.html`).

## Key Features & Business Rules
- **12-Table 3NF Relational Schema:** Models providers, vehicle types, GSU service zones, parking areas/racks, vehicles, batteries, riders, technicians, trips, battery swaps, maintenance tickets, and relocation tasks with `CHECK`/`UNIQUE` constraints, `ON DELETE RESTRICT` rules, and B-tree indexes.
- **Database-Enforced Guardrails & Triggers:**
  - Blocks rentals on vehicles with `< 20%` battery charge or unserviceable batteries.
  - Row-locks active vehicles (`SELECT ... FOR UPDATE`) to prevent double-booking or concurrent state conflicts.
  - Enforces same-provider technician assignments across maintenance tickets, battery swaps, and relocations.
  - Automatically syncs vehicle GPS coordinates and parking hub assignments upon trip completion and relocation completion.
- **Trip & Battery-Range Validation:** Calculates estimated end battery charge and enforces maximum trip distance based on remaining battery percentage and vehicle-type drain rates (`6%/km` for e-bikes, `8%/km` for e-scooters).
- **Battery Charging Dock & Swaps:** Supports recharging unmounted spare batteries and eligible mounted batteries (`>= 80%` required for swaps), filtering spare batteries for charging, and recording same-provider battery replacements.
- **Maintenance & Technician Workbench:**
  - Create maintenance tickets with optional immediate technician assignment or leave unassigned for field claim.
  - Filter tickets by **High Priority** (`high` and `critical`) or specific priority levels.
  - Dedicated **Technician Workbench** view allowing technicians to claim unassigned tickets for their provider, keep vehicles in `maintenance` (`in_progress`), log resolution notes, close repairs, or retire unrecoverable vehicles (`operational_status = 'retired'`).
- **Operational Analytics:** Real-time reporting across peak trip demand, provider and vehicle-type usage, maintenance SLA/backlog metrics, repeat-issue vehicles, low-battery queues, and zone flow/rebalancing decisions.

## Project Structure
- `db/01_schema.sql` — 3NF relational tables, `CHECK`/`UNIQUE` constraints, `ON DELETE RESTRICT` rules, and B-tree indexes.
- `db/02_triggers.sql` — PL/pgSQL triggers enforcing business rules (`FR2`–`FR7`) and row-level locking (`SELECT ... FOR UPDATE`).
- `db/seeds/03_seed_data.sql` — Base synthetic dataset for GSU zones, providers, vehicles, batteries, riders, and technicians.
- `db/seeds/04_seed_expansion.sql` — Expanded synthetic dataset covering additional trips, battery states, maintenance tickets, and relocations.
- `db/queries.sql` — Operational and analytical SQL queries tagged with `FR1`–`FR11`.
- `backend/app/main.py` — FastAPI application, Pydantic request models, database routes, and static UI serving.
- `backend/app/db.py` — PostgreSQL connection helper (`get_db`).
- `backend/app/static/index.html` — Live Fleet Console web UI.
- `backend/requirements.txt` — Python dependencies for the API and `pytest` verification suite.
- `docs/` — ER diagram, 3NF relational schema diagram, data dictionary, AI usage log, and final report documentation.

## Quick Start (Clean Database Setup)

### 1. Configure Environment Variables
Copy `.env.example` to `.env` (`.env` is gitignored so local credentials stay out of version control):

**macOS / Linux:**
```bash
cp -n .env.example .env

```

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env -ErrorAction SilentlyContinue

```

### 2. Start PostgreSQL with Docker Compose

Ensure Docker Desktop is running, then launch the PostgreSQL container (`atlanta_micromobility_db` on port `5432`):

```bash
docker compose up -d

```

To reset the database volume and cleanly re-run all schema, trigger, and seed initialization scripts:

```bash
docker compose down -v && docker compose up -d

```

*(Optional)* If `db/seeds/04_seed_expansion.sql` is not auto-loaded by your Compose init mount, load it manually:

```bash
docker exec -i atlanta_micromobility_db psql -U postgres -d urban_micromobility < db/seeds/04_seed_expansion.sql

```

### 3. Set Up Python Environment & Start FastAPI

Run Uvicorn from the repository root so `backend.app.db` resolves cleanly:

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload

```

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python -m uvicorn backend.app.main:app --reload

```

### 4. Access the Application

* **Live Operations Console:** `http://127.0.0.1:8000/`
* **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`
* **Health Check:** `http://127.0.0.1:8000/health`

## API Endpoints Overview

* `GET /health` — Verifies API and PostgreSQL connectivity.
* `GET /reference-data` — Returns reference lookup tables and operational records used by the UI.
* `GET /vehicles/all` & `GET /vehicles/available` — Lists fleet vehicles with optional `provider_id`, `type_id`, and `zone_id` filters, or filters to available vehicles with serviceable batteries (`>= 20%`).
* `PATCH /vehicles/{vehicle_id}/retire` — Marks a non-active vehicle as `retired`.
* `POST /trips/start` & `PATCH /trips/{trip_id}/complete` — Starts a trip and completes an active trip with battery-range checks.
* `PATCH /batteries/{battery_id}/charge` — Recharges a spare or eligible mounted battery and marks it `serviceable`.
* `POST /battery-swaps` — Records a same-provider battery swap using a serviceable spare at `>= 80%` charge.
* `POST /maintenance-tickets` & `PATCH /maintenance-tickets/{ticket_id}` — Creates maintenance tickets and updates technician assignment, status, or resolution notes.
* `POST /relocation-tasks` & `PATCH /relocation-tasks/{task_id}/complete` — Dispatches and completes vehicle relocation tasks.
* `GET /reports/low-battery`, `GET /reports/trip-demand`, `GET /reports/provider-usage`, `GET /reports/maintenance-performance`, `GET /reports/relocation-decisions` — Operational and analytical reporting endpoints.
* `DELETE /trips/{trip_id}`, `DELETE /maintenance-tickets/{ticket_id}`, `DELETE /vehicles/{vehicle_id}` — Deletes records where foreign-key constraints permit.

## Functional Requirements Mapping (FR1–FR11)

| Requirement | Description | API Endpoint | Database Logic |
| --- | --- | --- | --- |
| **FR1** | Search available vehicles by provider, type, and GSU zone (`>= 20%` battery) | `GET /vehicles/available` | Multi-table join filtering `operational_status = 'available'` and `charge_percentage >= 20` |
| **FR2** | Start a trip and lock vehicle/rider availability | `POST /trips/start` | `trg_before_trip_insert` row-locks vehicle (`FOR UPDATE`) and validates charge/status |
| **FR3** | Complete a trip, update location/battery, and flag low charge | `PATCH /trips/{trip_id}/complete` | Range validation + `UPDATE trip` trigger syncing coordinates, battery, and status |
| **FR4** | Identify low-battery vehicles below threshold | `GET /reports/low-battery` | Joins `vehicle`, `provider`, `battery`, and `service_zone` ordered lowest charge first |
| **FR5** | Record a same-provider battery replacement (`>= 80%` spare) | `POST /battery-swaps` | Validates spare charge `>= 80%` + `trg_before_battery_swap` provider match |
| **FR6** | Create, assign, update, filter, and close maintenance tickets | `POST /maintenance-tickets`, `PATCH /maintenance-tickets/{ticket_id}` | Updates ticket status, technician assignment, resolution notes, and vehicle status |
| **FR7** | Create and complete vehicle relocation tasks | `POST /relocation-tasks`, `PATCH /relocation-tasks/{task_id}/complete` | Dispatches provider-matched relocation and updates destination rack coordinates |
| **FR8** | Analyze peak trip demand by zone, date, and hour | `GET /reports/trip-demand` | Aggregates completed trip counts and average duration by zone, date, and hour |
| **FR9** | Compare provider and vehicle-type utilization | `GET /reports/provider-usage` | Aggregates completed trips, total km, and average duration by provider and type |
| **FR10** | Evaluate maintenance SLA performance and repeat-issue vehicles | `GET /reports/maintenance-performance` | Computes unresolved counts, open age hours, resolution hours, and `>= 2` ticket flags |
| **FR11** | Support zone rebalancing decisions | `GET /reports/relocation-decisions` | CTE comparing zone departures, arrivals, net flow, and current available vehicles |

## Verification & Testing

Run the automated `pytest` verification suite from the repository root while the PostgreSQL container is running:

```bash
pytest

```

## Troubleshooting

* **Dashboard shows `0` across KPI cards / empty tables:** Confirm Docker Desktop is running, `.env` exists in the repo root, and run `docker compose down -v && docker compose up -d` followed by a browser hard refresh (`Cmd + Shift + R` on Mac, `Ctrl + Shift + R` on Windows).
* **`No module named backend` when starting Uvicorn:** Ensure you are running `python -m uvicorn backend.app.main:app --reload` from the root `urban-micromobility-db` directory rather than inside `backend/`.

```

```
