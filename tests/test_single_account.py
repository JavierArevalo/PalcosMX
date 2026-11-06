"""The single account model (docs/adr/0001): anyone rents, owning is a
reviewed capability, nobody rents their own palco."""
import pytest

import app as palcos
from booking_engine import UNVERIFIED_OWNER_MESSAGE, REJECTED_OWNER_MESSAGE
from tests.helpers import signup, demo_owner, listing, accepted_request, REQUEST


@pytest.fixture
def owner_and_box():
    return demo_owner(palcos.app)


def test_signup_with_a_role_field_makes_an_ordinary_account(client):
    r = client.post("/api/auth/signup", json={"name": "A", "email": "role@example.com",
                                              "password": "correct-horse-battery", "role": "owner"})
    body = r.get_json()
    assert r.status_code == 201
    assert body["owner"] is None and body["preferences"] is not None and "role" not in body


def test_request_needs_a_social_account(owner_and_box):
    owner, box_id = owner_and_box
    listing(owner, box_id, "2027-03-01")
    renter = signup(palcos.app, social=False)
    r = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-03-01"})
    assert r.status_code == 400 and r.get_json()["needs_social_media"] is True
    renter.put("/api/auth/social-media", json={"platform": "x", "handle": "@ok"})
    assert renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-03-01"}).status_code == 201


def test_owner_profile_is_idempotent_and_gates_suite_creation(client):
    renter = signup(palcos.app)
    stadium = renter.get("/api/stadiums").get_json()[0]["id"]
    r = renter.post("/api/my/boxes", json={"stadium_id": stadium, "capacity": 10})
    assert r.status_code == 403 and r.get_json()["needs_owner_profile"] is True
    first = renter.post("/api/auth/owner-profile").get_json()["owner"]
    second = renter.post("/api/auth/owner-profile").get_json()["owner"]
    assert first == second == {"status": "draft"}
    r = renter.post("/api/my/boxes", json={"stadium_id": stadium, "capacity": 10})
    assert r.status_code == 201
    assert renter.get("/api/auth/me").get_json()["owner"] == {"status": "pending"}


def test_only_verified_owners_publish_and_rejection_applies_immediately():
    renter = signup(palcos.app)
    renter.post("/api/auth/owner-profile")
    stadium = renter.get("/api/stadiums").get_json()[0]["id"]
    box_id = renter.post("/api/my/boxes", json={"stadium_id": stadium, "capacity": 10}).get_json()["id"]
    r = renter.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-04-01", "price": 100})
    assert r.status_code == 403 and r.get_json()["error"] == UNVERIFIED_OWNER_MESSAGE

    me = renter.get("/api/auth/me").get_json()
    palcos.engine.set_owner_status(me["id"], "verified")
    palcos.db_session.commit()
    assert renter.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-04-01", "price": 100}).status_code == 201

    palcos.engine.set_owner_status(me["id"], "rejected")
    palcos.db_session.commit()
    r = renter.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-04-02", "price": 100})
    assert r.status_code == 403 and r.get_json()["error"] == REJECTED_OWNER_MESSAGE
    assert renter.post("/api/my/boxes", json={"stadium_id": stadium, "capacity": 5}).status_code == 403


def test_a_renter_who_becomes_an_owner_keeps_history_and_still_rents(owner_and_box):
    owner, box_id = owner_and_box
    listing(owner, box_id, "2027-05-01")
    listing(owner, box_id, "2027-05-02")
    renter = signup(palcos.app)
    accepted_request(renter, owner, box_id, "2027-05-01")
    renter.post("/api/auth/owner-profile")
    assert len(renter.get("/api/my/requests").get_json()) == 1
    assert renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-05-02"}).status_code == 201


def test_nobody_rents_their_own_palco_and_owners_cannot_touch_others_requests(owner_and_box):
    owner, box_id = owner_and_box
    listing(owner, box_id, "2027-06-01")
    owner.put("/api/auth/social-media", json={"platform": "x", "handle": "@sofia"})
    r = owner.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-06-01"})
    assert r.status_code == 400 and "tuyo" in r.get_json()["error"]

    renter = signup(palcos.app)
    rid = accepted_request(renter, owner, box_id, "2027-06-01")
    other = palcos.app.test_client()
    assert other.post("/api/auth/login", json={"email": "ricardo@example.com",
                                               "password": "seed-password-for-tests"}).status_code == 200
    assert other.post(f"/api/requests/{rid}/reject", json={}).status_code == 403
    assert other.get(f"/api/boxes/{box_id}/requests").status_code == 403
