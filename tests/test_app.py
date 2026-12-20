import base64
import os
import tempfile

# Configure an isolated SQLite database before importing the application.
_db = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
_db.close()
os.environ["CRAWLPAY_PORTAL_DB"] = _db.name
os.environ["PILOT_PASSWORD"] = "pilot-test-secret-12345"
os.environ["OWNER_PASSWORD"] = "owner-test-secret-67890"
os.environ.pop("DATABASE_URL", None)
os.environ.pop("WP_TRIAL_KEY", None)
os.environ.pop("WP_TRIAL_HOST", None)

from fastapi.testclient import TestClient
import app

client = TestClient(app.app)
BASIC = "Basic " + base64.b64encode(b"pilot:pilot-test-secret-12345").decode()


def call(method, path, *, token=None, json=None, headers=None):
    h = {"Authorization": BASIC}
    if token:
        h["X-Session"] = token
    if headers:
        h.update(headers)
    return client.request(method, path, json=json, headers=h)


def account(role, name, password="password-test-123"):
    r = call("POST", "/account/register", json={
        "role": role, "name": name, "password": password
    })
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_health_and_owner_bootstrap():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "sqlite"
    r = call("POST", "/account/login", json={
        "role": "management", "name": "owner",
        "password": "owner-test-secret-67890"
    })
    assert r.status_code == 200, r.text
    assert call("POST", "/account/register", json={
        "role": "management", "name": "intruder",
        "password": "password-test-123"
    }).status_code == 403


def test_publisher_can_add_multiple_independent_sites():
    token = account("publisher", "publisher_a")
    for host in ("first-example.org", "second-example.net"):
        r = call("POST", "/sites", token=token, json={"domain": host})
        assert r.status_code == 200, r.text
    data = call("GET", "/dashboard", token=token).json()
    domains = {s["domain"] for s in data["sites"]}
    assert {"first-example.org", "second-example.net"} <= domains
    assert len([s for s in data["sites"] if s["domain"].endswith(".test")]) == 1


def test_verified_sample_site_gateway_settlement_is_idempotent():
    publisher = account("publisher", "publisher_b")
    p_data = call("GET", "/dashboard", token=publisher).json()
    sample = next(s for s in p_data["sites"] if s["domain"].endswith(".test"))
    sid, host = sample["id"], sample["domain"]

    key_response = call("POST", f"/sites/{sid}/rotate", token=publisher, json={})
    assert key_response.status_code == 200, key_response.text
    site_key = key_response.json()["secret"]

    company = account("company", "buyer_a")
    assert call("POST", "/credits", token=company, json={"plan": "Starter"}).status_code == 200
    ticket_response = call("POST", "/ticket", token=company,
                           json={"site": sid, "path": "/article"})
    assert ticket_response.status_code == 200, ticket_response.text
    ticket = ticket_response.json()["ticket"]

    gateway_headers = {"X-Site-Key": site_key, "X-Site-Host": host}
    check = call("POST", "/gateway/check", json={"enabled": False}, headers=gateway_headers)
    assert check.status_code == 200, check.text

    claim = call("POST", "/gateway/claim",
                 json={"ticket": ticket, "path": "/article"}, headers=gateway_headers)
    assert claim.status_code == 200, claim.text
    event_id = claim.json()["id"]

    receipt = call("POST", "/gateway/receipt",
                   json={"id": event_id, "success": True}, headers=gateway_headers)
    assert receipt.status_code == 200 and receipt.json()["state"] == "paid"
    duplicate = call("POST", "/gateway/receipt",
                     json={"id": event_id, "success": True}, headers=gateway_headers)
    assert duplicate.status_code == 200 and duplicate.json()["state"] == "paid"

    p_after = call("GET", "/dashboard", token=publisher).json()
    assert p_after["totals"]["paid"] == 1
    assert p_after["totals"]["earned"] == 80


def test_role_boundary_blocks_publisher_from_management_actions():
    publisher = account("publisher", "publisher_c")
    r = call("POST", "/members/999/suspend", token=publisher, json={})
    assert r.status_code == 403
