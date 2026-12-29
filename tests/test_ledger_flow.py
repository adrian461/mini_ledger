import uuid
import httpx
import pytest

BASE_URL = "http://127.0.0.1:8000"


@pytest.fixture
def client():
    with httpx.Client(base_url=BASE_URL, timeout=10.0) as c:
        yield c


def test_idempotency_and_conflicts_flow(client: httpx.Client):
    suffix = uuid.uuid4().hex[:8]
    rng = uuid.uuid4().int
    period = f"{2090 + (rng % 9)}-{(rng % 12) + 1:02d}"
    invoice_number = f"FV-TEST-{suffix}"


    # 1. Vytvorenie obdobia (ak už existuje, očakávaj 409)
    r_period = client.post("/periods", json={"period": period})
    assert r_period.status_code in (201, 409)

    # 2. Vytvorenie faktúry + overenie duplicity (409)
    invoice_payload = {
        "number": invoice_number,
        "customer_name": "Test s.r.o.",
        "amount_total": 100.00,
        "period": period,
    }
    r_inv = client.post("/invoices", json=invoice_payload)
    assert r_inv.status_code == 201
    invoice_id = r_inv.json()["id"]

    r_inv_dup = client.post("/invoices", json=invoice_payload)
    assert r_inv_dup.status_code == 409

    # 3. Vystavenie faktúry + opätovné vystavenie (409)
    assert client.post(f"/invoices/{invoice_id}/issue").status_code in (200, 201)
    assert client.post(f"/invoices/{invoice_id}/issue").status_code == 409

    # 4. Platba s Idempotency-Key + opakovanie s rovnakým kľúčom
    pay_key = f"pay-{suffix}"
    r_pay1 = client.post(
        "/payments",
        headers={"Idempotency-Key": pay_key},
        json={"external_ref": f"BANK-{suffix}", "amount": 60.00},
    )
    assert r_pay1.status_code == 201
    payment_id = r_pay1.json()["id"]

    r_pay2 = client.post(
        "/payments",
        headers={"Idempotency-Key": pay_key},
        json={"external_ref": f"BANK-{suffix}", "amount": 60.00},
    )
    assert r_pay2.status_code in (200, 201)
    assert r_pay2.json()["id"] == payment_id

    # 5. Alokácia + preplatok s novým kľúčom (409)
    alloc_key = f"alloc-{suffix}"
    r_alloc = client.post(
        f"/invoices/{invoice_id}/allocate",
        headers={"Idempotency-Key": alloc_key},
        json={"payment_id": payment_id, "amount": 60.00, "period": period},
    )
    assert r_alloc.status_code == 201

    r_over = client.post(
        f"/invoices/{invoice_id}/allocate",
        headers={"Idempotency-Key": f"{alloc_key}-over"},
        json={"payment_id": payment_id, "amount": 60.00, "period": period},
    )
    assert r_over.status_code == 409
