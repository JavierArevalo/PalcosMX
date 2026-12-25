"""Invite-only listings: hidden from every renter feed, reachable only by
their own direct link (/api/listings/<id>), still bookable like any other."""
import app as palcos
from tests.helpers import signup, demo_owner, listing, REQUEST


def test_private_listing_is_hidden_from_the_general_feed():
    owner, box_id = demo_owner(palcos.app)
    public = listing(owner, box_id, "2027-09-01")
    private = listing(owner, box_id, "2027-09-02", is_private=True)

    feed_ids = {e["listing_id"] for e in owner.get("/api/feed/available").get_json()}
    assert public["listing_id"] in feed_ids
    assert private["listing_id"] not in feed_ids


def test_private_listing_is_hidden_from_the_by_stadium_feed():
    owner, box_id = demo_owner(palcos.app)
    stadium_id = owner.get("/api/stadiums").get_json()[0]["id"]
    private = listing(owner, box_id, "2027-09-03", is_private=True)

    feed_ids = {e["listing_id"] for e in owner.get(f"/api/feed/by-stadium/{stadium_id}").get_json()}
    assert private["listing_id"] not in feed_ids


def test_private_listing_reachable_by_its_own_direct_link():
    owner, box_id = demo_owner(palcos.app)
    private = listing(owner, box_id, "2027-09-04", is_private=True)

    r = owner.get(f"/api/listings/{private['listing_id']}")
    assert r.status_code == 200
    body = r.get_json()
    assert body["listing_id"] == private["listing_id"]
    assert body["box_id"] == box_id
    assert body["date"] == "2027-09-04"


def test_unknown_listing_id_404s():
    owner, _ = demo_owner(palcos.app)
    assert owner.get("/api/listings/does-not-exist").status_code == 404


def test_private_listing_can_still_be_requested_directly():
    owner, box_id = demo_owner(palcos.app)
    private = listing(owner, box_id, "2027-09-05", is_private=True)
    renter = signup(palcos.app)

    r = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-09-05"})
    assert r.status_code == 201, r.get_json()
