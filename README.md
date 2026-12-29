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
- `backend/` — FastAPI app, routes, schemas, and ledger logic[cite: 6]
- `db/migrations/` — Database schema and migration scripts[cite: 6]
- `tests/` — Automated test suite[cite: 6]
- `docker-compose.yml` — Local PostgreSQL service definition[cite: 6]

## Quickstart
1. Start PostgreSQL in Docker:
   ```powershell
   docker compose up -d
   ```
2. Activate the Python virtual environment and install dependencies (if needed):
   ```powershell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Run database migrations from `db/migrations/`:
   ```powershell
   # Run your project's migration tool or apply SQL files in db/migrations/
   ```
4. Start the FastAPI server:
   ```powershell
   uvicorn backend.main:app --reload
   ```
5. Open Swagger UI and verify the database:
   - API docs: `http://localhost:8000/docs`
   - SQL audit: open `mini_ledger_audit.sql` in DBeaver and run with `Alt + X`

## Verification
- Run `pytest` (or your test runner) inside `tests/`.
- Open `mini_ledger_audit.sql` in DBeaver and run the multi-query audit (`Alt + X`) to inspect invoices, allocations, and `ledger_entries` together.
