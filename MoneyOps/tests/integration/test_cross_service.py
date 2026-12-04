"""Black-box cross-service integration tests for MoneyOps.

Runs against a live API Gateway or backend with a real database:
    pytest tests/integration -q

Environment (defaults target the local E2E user):
    MONEYOPS_API_URL=http://localhost:8000
    MONEYOPS_EMAIL=e2e_661579387@example.com
    MONEYOPS_PASSWORD=Passw0rd!123
    MONEYOPS_TEAM_CODE=1234

The suite exercises auth, multi-tenant isolation, client/invoice CRUD,
payments, pagination, idempotency, and the session-scoped OrgContext
regression (a second request on the same HTTP session must still be scoped).
"""

import os
import uuid
from datetime import date, timedelta

import httpx
import pytest

API = os.getenv("MONEYOPS_API_URL", "http://localhost:8000").rstrip("/")
EMAIL = os.getenv("MONEYOPS_EMAIL", "e2e_661579387@example.com")
PASSWORD = os.getenv("MONEYOPS_PASSWORD", "Passw0rd!123")
TEAM_CODE = os.getenv("MONEYOPS_TEAM_CODE", "1234")

state = {}


def token_from(payload):
    return payload["data"]["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=API, timeout=60) as c:
        yield c


@pytest.fixture(scope="module")
def session(client):
    r = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    state["token"] = token_from(r.json())
    return client


def test_01_login_returns_token(client):
    r = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    assert token_from(r.json())
    assert r.json()["data"]["orgId"]


def test_02_login_rejects_bad_password(client):
    r = client.post("/api/auth/login", json={"email": EMAIL, "password": "wrong-password"})
    assert r.status_code in (401, 403)


def test_03_me_returns_authenticated_org(session):
    r = session.get("/api/users/me", headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["email"] == EMAIL
    assert body["orgId"]
    state["org_id"] = body["orgId"]


def test_04_invalid_token_is_rejected():
    with httpx.Client(base_url=API, timeout=60) as fresh:
        r = fresh.get("/api/users/me", headers={"Authorization": "Bearer not-a-jwt"})
        assert r.status_code == 401


def test_05_create_client(session):
    suffix = uuid.uuid4().hex[:8]
    state["suffix"] = suffix
    r = session.post("/api/clients", headers=auth(state["token"]), json={
        "name": f"Integration Client {suffix}",
        "email": f"integration-{suffix}@example.com",
        "phoneNumber": "5550100",
        "company": f"Integration Co {suffix}",
        "teamActionCode": TEAM_CODE,
        "source": "MANUAL",
        "currency": "USD",
        "paymentTerms": 30,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"]
    assert body["orgId"] == state["org_id"]
    state["client_id"] = body["id"]


def test_06_get_client(session):
    r = session.get(f"/api/clients/{state['client_id']}", headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["id"] == state["client_id"]


def test_07_update_client(session):
    r = session.put(f"/api/clients/{state['client_id']}", headers=auth(state["token"]), json={
        "name": f"Integration Client Updated {state['suffix']}",
        "email": f"integration-{state['suffix']}@example.com",
        "company": f"Integration Co {state['suffix']}",
        "status": "ACTIVE",
    })
    assert r.status_code == 200, r.text
    assert "Updated" in r.json()["name"]


def test_08_search_client(session):
    r = session.get("/api/clients/search", headers=auth(state["token"]),
                    params={"q": state["suffix"]})
    assert r.status_code == 200, r.text
    assert any(c["id"] == state["client_id"] for c in r.json())


def test_09_create_invoice(session):
    r = session.post("/api/invoices", headers=auth(state["token"]), json={
        "invoiceNumber": f"INV-{state['suffix']}",
        "clientId": state["client_id"],
        "issueDate": str(date.today()),
        "dueDate": str(date.today() + timedelta(days=30)),
        "status": "DRAFT",
        "currency": "USD",
        "teamActionCode": TEAM_CODE,
        "source": "MANUAL",
        "items": [{
            "type": "SERVICE",
            "description": "Consulting",
            "quantity": None,
            "rate": 100,
            "gstPercent": 0,
        }],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"]
    assert body["orgId"] == state["org_id"]
    state["invoice_id"] = body["id"]
    state["invoice_total"] = float(body["totalAmount"])


def test_10_get_invoice(session):
    r = session.get(f"/api/invoices/{state['invoice_id']}", headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["id"] == state["invoice_id"]


def test_11_preview_invoice_totals(session):
    r = session.post("/api/invoices/preview", headers=auth(state["token"]), json={
        "clientId": state["client_id"],
        "issueDate": str(date.today()),
        "dueDate": str(date.today() + timedelta(days=10)),
        "currency": "USD",
        "items": [{"type": "SERVICE", "description": "Preview", "quantity": None,
                   "rate": 250, "gstPercent": 0}],
    })
    assert r.status_code == 200, r.text
    assert float(r.json()["totalAmount"]) == 250.0


def test_12_list_invoices_is_paginated(session):
    r = session.get("/api/invoices", headers=auth(state["token"]),
                    params={"page": 0, "size": 5})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "content" in body
    assert len(body["content"]) <= 5


def test_13_filter_invoices_by_client(session):
    r = session.get("/api/invoices", headers=auth(state["token"]),
                    params={"clientId": state["client_id"]})
    assert r.status_code == 200, r.text
    assert any(i["id"] == state["invoice_id"] for i in r.json()["content"])


def test_14_second_write_on_same_session_is_scoped(session):
    """Regression: Spring session auth must still populate OrgContext."""
    r = session.post("/api/invoices", headers=auth(state["token"]), json={
        "invoiceNumber": f"INV-{state['suffix']}-B",
        "clientId": state["client_id"],
        "issueDate": str(date.today()),
        "dueDate": str(date.today() + timedelta(days=15)),
        "status": "DRAFT",
        "currency": "USD",
        "teamActionCode": TEAM_CODE,
        "source": "MANUAL",
        "items": [{"type": "SERVICE", "description": "Follow-up", "quantity": None,
                   "rate": 50, "gstPercent": 0}],
    })
    assert r.status_code == 200, r.text
    state["second_invoice_id"] = r.json()["id"]


def test_15_record_partial_payment(session):
    r = session.post(f"/api/invoices/{state['invoice_id']}/payment",
                     headers=auth(state["token"]), json={
                         "amount": 40,
                         "currency": "USD",
                         "type": "INCOME",
                         "paymentMethod": "CASH",
                         "transactionDate": str(date.today()),
                         "description": "integration partial payment",
                     })
    assert r.status_code == 200, r.text
    assert r.json()["success"] is True
    state["payment_id"] = r.json()["data"]["id"]


def test_16_invoice_balance_reflects_payment(session):
    r = session.get(f"/api/invoices/{state['invoice_id']}", headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    expected = round(state["invoice_total"] - 40, 2)
    assert round(float(body["balanceDue"]), 2) == expected
    assert round(float(body["amountPaid"]), 2) == 40.0


def test_17_invoice_payments_are_listed(session):
    r = session.get(f"/api/invoices/{state['invoice_id']}/payments",
                    headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    assert any(p["id"] == state["payment_id"] for p in r.json())


def test_18_cross_org_client_is_isolated():
    suffix = uuid.uuid4().hex[:8]
    with httpx.Client(base_url=API, timeout=60) as other:
        reg = other.post("/api/auth/register", json={
            "name": f"Other Org {suffix}",
            "email": f"other-{suffix}@example.com",
            "password": "Passw0rd!123",
            "orgName": f"Other Org {suffix}",
        })
        assert reg.status_code == 200, reg.text
        other_token = token_from(reg.json())
        r = other.get(f"/api/clients/{state['client_id']}", headers=auth(other_token))
        assert r.status_code in (403, 404)


def test_19_cross_org_invoice_is_isolated():
    suffix = uuid.uuid4().hex[:8]
    with httpx.Client(base_url=API, timeout=60) as other:
        reg = other.post("/api/auth/register", json={
            "name": f"Other Org B {suffix}",
            "email": f"other-b-{suffix}@example.com",
            "password": "Passw0rd!123",
            "orgName": f"Other Org B {suffix}",
        })
        assert reg.status_code == 200, reg.text
        other_token = token_from(reg.json())
        r = other.get(f"/api/invoices/{state['invoice_id']}", headers=auth(other_token))
        assert r.status_code in (403, 404)


def test_20_idempotent_invoice_creation_replays(session):
    key = str(uuid.uuid4())
    payload = {
        "invoiceNumber": f"INV-{state['suffix']}-IDEM",
        "clientId": state["client_id"],
        "issueDate": str(date.today()),
        "dueDate": str(date.today() + timedelta(days=10)),
        "status": "DRAFT",
        "currency": "USD",
        "teamActionCode": TEAM_CODE,
        "source": "MANUAL",
        "items": [{"type": "SERVICE", "description": "Idempotent", "quantity": None,
                   "rate": 10, "gstPercent": 0}],
    }
    headers = {**auth(state["token"]), "Idempotency-Key": key}
    first = session.post("/api/invoices", headers=headers, json=payload)
    assert first.status_code == 200, first.text
    second = session.post("/api/invoices", headers=headers, json=payload)
    assert second.status_code == 200, second.text
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert second.json()["id"] == first.json()["id"]
    state["idem_invoice_id"] = first.json()["id"]


def test_21_idempotency_conflict_on_changed_payload(session):
    key = str(uuid.uuid4())
    headers = {**auth(state["token"]), "Idempotency-Key": key}
    base = {
        "clientId": state["client_id"],
        "issueDate": str(date.today()),
        "dueDate": str(date.today() + timedelta(days=10)),
        "status": "DRAFT",
        "currency": "USD",
        "teamActionCode": TEAM_CODE,
        "source": "MANUAL",
        "items": [{"type": "SERVICE", "description": "Conflict", "quantity": None,
                   "rate": 10, "gstPercent": 0}],
    }
    first = session.post("/api/invoices", headers=headers,
                         json={**base, "invoiceNumber": f"INV-{state['suffix']}-C1"})
    assert first.status_code == 200, first.text
    second = session.post("/api/invoices", headers=headers,
                          json={**base, "invoiceNumber": f"INV-{state['suffix']}-C2"})
    assert second.status_code == 409
    state["conflict_invoice_id"] = first.json()["id"]


def test_22_delete_invoice(session):
    r = session.delete(f"/api/invoices/{state['second_invoice_id']}",
                       headers=auth(state["token"]))
    assert r.status_code == 204, r.text


def test_23_delete_cancels_invoice(session):
    r = session.get(f"/api/invoices/{state['second_invoice_id']}",
                    headers=auth(state["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "CANCELLED"


def test_24_cleanup(session):
    for key in ("invoice_id", "idem_invoice_id", "conflict_invoice_id"):
        invoice_id = state.get(key)
        if invoice_id:
            session.delete(f"/api/invoices/{invoice_id}", headers=auth(state["token"]))
    if state.get("client_id"):
        session.delete(f"/api/clients/{state['client_id']}", headers=auth(state["token"]))
