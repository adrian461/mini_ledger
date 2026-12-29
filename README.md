# mini_ledger

A FastAPI and PostgreSQL accounting API focused on immutable-style posting boundaries, payment allocations, and fast local auditability.

## Core Accounting Rules
- **DRAFT**: Editable invoice state with no impact on `ledger_entries`.
- **ISSUED**: Finalized invoice state that commits to `ledger_entries` and becomes eligible for payment allocation.
- **Allocations & Balances**: Link payments to issued invoices so remaining balances and audit totals can be verified directly from persisted records.

## Stack & Ports
- **API**: FastAPI + Uvicorn (`http://localhost:8000`, Swagger UI at `http://localhost:8000/docs`)
- **Database**: PostgreSQL via Docker (`localhost:5433`)
- **SQL Audit**: DBeaver (`mini_ledger_audit.sql` executed with `Alt + X`)

## Project Structure
- `backend/` — FastAPI app, routes, schemas, and ledger logic
- `db/migrations/` — Database schema and migration scripts
- `tests/` — Automated test suite
- `docker-compose.yml` — Local PostgreSQL service definition

## Quickstart
1. Start PostgreSQL:
   ```powershell
   docker compose up -d
