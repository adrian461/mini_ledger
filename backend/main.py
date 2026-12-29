from decimal import Decimal
from uuid import uuid4
from fastapi import FastAPI, Header, HTTPException, Request
from psycopg import errors
from pydantic import BaseModel, Field

from db import get_db_connection

app = FastAPI(title="Mini-Ledger Accounting API")


class PeriodCreate(BaseModel):
    period: str = Field(..., pattern=r"^\d{4}-\d{2}$", examples=["2026-12"])


class InvoiceCreate(BaseModel):
    number: str = Field(..., min_length=1)
    customer_name: str = Field(..., min_length=1)
    amount_total: Decimal = Field(..., gt=0)
    period: str = Field(..., pattern=r"^\d{4}-\d{2}$")


class PaymentCreate(BaseModel):
    external_ref: str = Field(..., min_length=1)
    amount: Decimal = Field(..., gt=0)


class AllocateRequest(BaseModel):
    payment_id: int = Field(..., gt=0)
    amount: Decimal = Field(..., gt=0)
    period: str = Field(..., pattern=r"^\d{4}-\d{2}$")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


def _ensure_period_open(cur, period: str) -> None:
    cur.execute(
        "SELECT period, is_closed FROM accounting_periods WHERE period = %s",
        (period,),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Period '{period}' not found")
    if row["is_closed"]:
        raise HTTPException(status_code=409, detail=f"Period '{period}' is closed")


@app.post("/periods", status_code=201)
def create_period(payload: PeriodCreate):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    INSERT INTO accounting_periods (period, is_closed)
                    VALUES (%s, FALSE)
                    RETURNING period, is_closed, closed_at
                    """,
                    (payload.period,),
                )
                return cur.fetchone()
            except errors.UniqueViolation:
                raise HTTPException(status_code=409, detail="Period already exists")


@app.post("/periods/{period}/close")
def close_period(period: str):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE accounting_periods
                SET is_closed = TRUE, closed_at = NOW()
                WHERE period = %s
                RETURNING period, is_closed, closed_at
                """,
                (period,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Period not found")
            return row


@app.post("/invoices", status_code=201)
def create_invoice(payload: InvoiceCreate):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            _ensure_period_open(cur, payload.period)
            try:
                cur.execute(
                    """
                    INSERT INTO invoices (number, customer_name, amount_total, status, period)
                    VALUES (%s, %s, %s, 'DRAFT', %s)
                    RETURNING id, number, customer_name, amount_total, status, period, created_at
                    """,
                    (payload.number, payload.customer_name, payload.amount_total, payload.period),
                )
                return cur.fetchone()
            except errors.UniqueViolation:
                raise HTTPException(status_code=409, detail="Invoice number already exists")


@app.post("/invoices/{invoice_id}/issue")
def issue_invoice(invoice_id: int):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, amount_total, status, period FROM invoices WHERE id = %s FOR UPDATE",
                (invoice_id,),
            )
            inv = cur.fetchone()
            if not inv:
                raise HTTPException(status_code=404, detail="Invoice not found")
            if inv["status"] != "DRAFT":
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot issue invoice in status '{inv['status']}'",
                )
            _ensure_period_open(cur, inv["period"])

            cur.execute(
                """
                INSERT INTO ledger_entries (entry_type, invoice_id, amount, signed_delta, period)
                VALUES ('INVOICE_ISSUE', %s, %s, %s, %s)
                """,
                (invoice_id, inv["amount_total"], inv["amount_total"], inv["period"]),
            )
            cur.execute(
                """
                UPDATE invoices
                SET status = 'ISSUED'
                WHERE id = %s
                RETURNING id, number, amount_total, status, period
                """,
                (invoice_id,),
            )
            return cur.fetchone()


@app.post("/payments", status_code=201)
def create_payment(
    payload: PaymentCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, external_ref, amount, idempotency_key, received_at
                FROM payments
                WHERE idempotency_key = %s
                """,
                (idempotency_key,),
            )
            existing = cur.fetchone()
            if existing:
                return existing

            try:
                cur.execute(
                    """
                    INSERT INTO payments (external_ref, amount, idempotency_key)
                    VALUES (%s, %s, %s)
                    RETURNING id, external_ref, amount, idempotency_key, received_at
                    """,
                    (payload.external_ref, payload.amount, idempotency_key),
                )
                return cur.fetchone()
            except errors.UniqueViolation:
                raise HTTPException(status_code=409, detail="Payment external_ref already exists")


@app.post("/invoices/{invoice_id}/allocate", status_code=201)
def allocate_payment(
    invoice_id: int,
    payload: AllocateRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, invoice_id, payment_id, amount FROM payment_allocations WHERE idempotency_key = %s",
                (idempotency_key,),
            )
            existing_alloc = cur.fetchone()
            if existing_alloc:
                return existing_alloc

            _ensure_period_open(cur, payload.period)

            cur.execute(
                "SELECT id, amount_total, status FROM invoices WHERE id = %s FOR UPDATE",
                (invoice_id,),
            )
            inv = cur.fetchone()
            if not inv:
                raise HTTPException(status_code=404, detail="Invoice not found")
            if inv["status"] in ("DRAFT", "PAID", "CANCELLED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot allocate payment to invoice in status '{inv['status']}'",
                )

            cur.execute(
                "SELECT id, amount FROM payments WHERE id = %s FOR UPDATE",
                (payload.payment_id,),
            )
            payment = cur.fetchone()
            if not payment:
                raise HTTPException(status_code=404, detail="Payment not found")

            cur.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS allocated_total
                FROM payment_allocations
                WHERE payment_id = %s
                """,
                (payload.payment_id,),
            )
            payment_allocated = Decimal(cur.fetchone()["allocated_total"])
            if payment_allocated + payload.amount > Decimal(payment["amount"]):
                raise HTTPException(status_code=409, detail="Payment remaining balance exceeded")

            cur.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS invoice_allocated
                FROM payment_allocations
                WHERE invoice_id = %s
                """,
                (invoice_id,),
            )
            invoice_allocated = Decimal(cur.fetchone()["invoice_allocated"])
            invoice_total = Decimal(inv["amount_total"])
            new_allocated = invoice_allocated + payload.amount
            if new_allocated > invoice_total:
                raise HTTPException(status_code=409, detail="Invoice overpayment is not allowed")

            cur.execute(
                """
                INSERT INTO payment_allocations (invoice_id, payment_id, amount, idempotency_key)
                VALUES (%s, %s, %s, %s)
                RETURNING id, invoice_id, payment_id, amount, idempotency_key
                """,
                (invoice_id, payload.payment_id, payload.amount, idempotency_key),
            )
            alloc = cur.fetchone()

            cur.execute(
                """
                INSERT INTO ledger_entries (entry_type, invoice_id, payment_id, amount, signed_delta, period)
                VALUES ('PAYMENT_ALLOCATION', %s, %s, %s, %s, %s)
                """,
                (invoice_id, payload.payment_id, payload.amount, -payload.amount, payload.period),
            )

            new_status = "PAID" if new_allocated == invoice_total else "PARTIALLY_PAID"
            cur.execute(
                "UPDATE invoices SET status = %s WHERE id = %s",
                (new_status, invoice_id),
            )
            return alloc


@app.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: int):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    i.id,
                    i.number,
                    i.customer_name,
                    i.amount_total,
                    i.status,
                    i.period,
                    v.ledger_balance,
                    v.remaining_to_pay
                FROM invoices i
                LEFT JOIN v_invoice_balance v ON v.invoice_id = i.id
                WHERE i.id = %s
                """,
                (invoice_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Invoice not found")
            return row
