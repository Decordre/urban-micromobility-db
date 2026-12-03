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
