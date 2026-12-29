-- Účtovné obdobia (napr. '2026-12')
CREATE TABLE IF NOT EXISTS accounting_periods (
    period TEXT PRIMARY KEY,
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    closed_at TIMESTAMPTZ
);

-- Faktúry
CREATE TABLE IF NOT EXISTS invoices (
    id BIGSERIAL PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    customer_name TEXT NOT NULL,
    amount_total NUMERIC(12, 2) NOT NULL CHECK (amount_total > 0),
    status TEXT NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID', 'CANCELLED')),
    period TEXT NOT NULL REFERENCES accounting_periods(period),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Prijaté platby
CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    external_ref TEXT NOT NULL UNIQUE,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    idempotency_key TEXT NOT NULL UNIQUE,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Účtovná kniha (append-only: žiadne DELETE/UPDATE na staré zápisy)
CREATE TABLE IF NOT EXISTS ledger_entries (
    id BIGSERIAL PRIMARY KEY,
    entry_type TEXT NOT NULL
        CHECK (entry_type IN ('INVOICE_ISSUE', 'PAYMENT_ALLOCATION', 'CREDIT_NOTE', 'REVERSAL')),
    invoice_id BIGINT NOT NULL REFERENCES invoices(id),
    payment_id BIGINT REFERENCES payments(id),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    signed_delta NUMERIC(12, 2) NOT NULL,
    period TEXT NOT NULL REFERENCES accounting_periods(period),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Idempotentné párovanie platieb (rovnaký kľúč nesmie priradiť platbu dvakrát rovnako)
CREATE TABLE IF NOT EXISTS payment_allocations (
    id BIGSERIAL PRIMARY KEY,
    invoice_id BIGINT NOT NULL REFERENCES invoices(id),
    payment_id BIGINT NOT NULL REFERENCES payments(id),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pohľad na vypočítaný zostatok faktúry z účtovnej knihy
CREATE OR REPLACE VIEW v_invoice_balance AS
SELECT
    i.id AS invoice_id,
    i.number,
    i.amount_total,
    COALESCE(SUM(le.signed_delta), 0)::NUMERIC(12, 2) AS ledger_balance,
    GREATEST(i.amount_total - COALESCE(SUM(le.signed_delta), 0), 0)::NUMERIC(12, 2) AS remaining_to_pay
FROM invoices i
LEFT JOIN ledger_entries le ON le.invoice_id = i.id
GROUP BY i.id, i.number, i.amount_total;
