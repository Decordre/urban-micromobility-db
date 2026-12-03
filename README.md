# Atlanta E-Scooter & E-Bike Operations (CSC 6710)

A full-stack relational database and FastAPI prototype for managing shared electric scooters and e-bikes across Georgia State University (GSU) service zones and downtown Atlanta. Built on a 12-table 3NF PostgreSQL 16 schema with PL/pgSQL triggers, analytical reporting endpoints, and a browser operations console (`backend/app/static/index.html`).

## Key Capabilities
- **12-Table 3NF Relational Schema:** Models providers, vehicle types, GSU service zones, parking areas/racks, vehicles, batteries, riders, technicians, trips, battery swaps, maintenance tickets, and relocation tasks with `CHECK`/`UNIQUE` constraints, `ON DELETE RESTRICT` rules, and B-tree indexes.
- **Database-Enforced Guardrails & Triggers:** Blocks rentals on vehicles below `20%` charge, row-locks active vehicles (`SELECT ... FOR UPDATE`), enforces provider-matched technicians, and syncs parking hub coordinates on trip completion and relocations.
- **Trip & Range Validation:** Supports starting and completing trips with automatic end-battery estimation and range limits based on remaining charge and per-kilometer drain (`6%/km` for e-bikes, `8%/km` for e-scooters).
- **Battery Charging & Swaps:** Recharges unmounted spare batteries and eligible mounted batteries, filters spare batteries for charging, and executes same-provider swaps using batteries at `>= 80%` charge.
- **Maintenance & Technician Workbench:** Supports creating tickets (with optional technician assignment), filtering high-priority/critical tickets, claiming/assigning tickets in a dedicated Technician Workbench, recording resolution notes, keeping vehicles in maintenance, or retiring vehicles (`operational_status = 'retired'`).
- **Operational Analytics:** Provides queries and API endpoints for peak trip demand, provider and vehicle-type utilization, maintenance SLA and repeat-issue vehicles, low-battery queues, and zone flow/rebalancing decisions.

## Project Structure
- `db/01_schema.sql` — 3NF relational tables, `CHECK`/`UNIQUE` constraints, `ON DELETE RESTRICT` rules, and B-tree indexes.
- `db/02_triggers.sql` — PL/pgSQL triggers enforcing business rules and row-level locking (`SELECT ... FOR UPDATE`).
- `db/seeds/03_seed_data.sql` — Base synthetic dataset for GSU zones, providers, vehicles, batteries, riders, and technicians.
- `db/seeds/04_seed_expansion.sql` — Expanded seed dataset for broader testing across statuses, trips, tickets, and relocations.
- `db/queries.sql` — Operational and analytical SQL queries.
- `backend/app/main.py` — FastAPI application, Pydantic request schemas, database routes, and static UI serving.
- `backend/app/db.py` — PostgreSQL connection helper (`get_db`).
- `backend/app/static/index.html` — Live Fleet Console web UI.
- `backend/requirements.txt` — Python dependencies for the API and test suite.
- `docs/` — Data dictionary, ER/relational diagrams, AI usage log, and final report documentation.

## Quick Start (Clean Database Setup)

### 1. Configure Environment Variables
Copy `.env.example` to `.env` (`.env` is gitignored so local credentials stay out of version control):

**macOS / Linux:**
```bash
cp -n .env.example .env
