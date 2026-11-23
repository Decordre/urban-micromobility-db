# Atlanta E-Scooter & E-Bike Operations (CSC 6710)

Relational database and FastAPI backend prototype for managing shared electric scooters and e-bikes across Georgia State University (GSU) service zones.

## Project Structure
- `db/01_schema.sql` — 3NF relational tables, `CHECK`/`UNIQUE` constraints, `ON DELETE RESTRICT` rules, and B-tree indexes.
- `db/02_triggers.sql` — PL/pgSQL triggers enforcing business rules (`FR2`–`FR7`) and row-level locking (`SELECT ... FOR UPDATE`).
- `db/seeds/03_seed_data.sql` — Synthetic dataset for GSU zones, providers, vehicles, batteries, riders, and technicians.
- `db/queries.sql` — Analytical and operational SQL queries tagged with `FR1`–`FR11`.
- `backend/` — Python FastAPI application and `pytest` verification suite.
- `docs/` — Data dictionary, AI usage log, and final report documentation.

## Quick Start (Clean Database Setup)
1. **Configure Environment Variables (No Hardcoded Passwords):**
   ```bash
   cp .env.example .env