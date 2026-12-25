"""Shared helpers for the booking and payment tests. Stripe is never
configured here (conftest blanks the key), so payments.py runs its
simulated twins and the whole lifecycle can be exercised offline."""
import datetime
import uuid

import payments

MX = payments.EVENT_TZ
REQUEST = {"event_type": "Prueba", "expected_guests": 2, "max_guests": 4, "needs_catering": False}
SEED_PASSWORD = "seed-password-for-tests"


def at(year, month, day, hour=12):
    return datetime.datetime(year, month, day, hour, tzinfo=MX)


def freeze(monkeypatch, when):
    """Pin payments.now (and the runner's clock) to `when`."""
    import runner
    monkeypatch.setattr(payments, "now", lambda: when)
    return when


def signup(app, name="Ana", confirm=True, social=True):
    client = app.test_client()
    r = client.post("/api/auth/signup", json={
        "name": name, "email": f"{uuid.uuid4().hex}@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 201, r.get_json()
    if confirm:
        assert client.post("/api/auth/confirm", json={"code": r.get_json()["demo_confirmation_code"]}).status_code == 200
    if social:
        client.put("/api/auth/social-media", json={"platform": "instagram", "handle": f"@{name.lower()}"})
    return client


def login(app, email, password=SEED_PASSWORD):
    client = app.test_client()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.get_json()
    return client


def demo_owner(app):
    """The first seeded owner (verified) with a fresh palco of their own, so
    tests can reuse the same dates without stepping on each other."""
    client = login(app, "sofia@example.com")
    stadium = client.get("/api/stadiums").get_json()[0]["id"]
    r = client.post("/api/my/boxes", json={"stadium_id": stadium, "capacity": 10,
                                           "location_in_stadium": "Pruebas", "description": "Palco de pruebas"})
    assert r.status_code == 201, r.get_json()
    return client, r.get_json()["id"]


def listing(owner, box_id, date, price=1000.0, is_private=False):
    r = owner.post(f"/api/boxes/{box_id}/listings", json={"date": date, "price": price, "is_private": is_private})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def accepted_request(renter, owner, box_id, date):
    r = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": date})
    assert r.status_code == 201, r.get_json()
    rid = r.get_json()["id"]
    assert owner.post(f"/api/requests/{rid}/accept").status_code == 200
    return rid


def my_request(client, rid):
    return next(r for r in client.get("/api/my/requests").get_json() if r["id"] == rid)
