"""Rules on a rent request's guest counts."""
import app as palcos
from tests.helpers import signup, demo_owner, listing, REQUEST


def test_guest_counts_cannot_exceed_the_palco_capacity():
    owner, box_id = demo_owner(palcos.app)  # capacity 10
    listing(owner, box_id, "2027-08-01")
    renter = signup(palcos.app)
    too_many = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-08-01",
                                                   "expected_guests": 8, "max_guests": 12})
    assert too_many.status_code == 400 and "capacidad" in too_many.get_json()["error"]
    ok = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-08-01",
                                             "expected_guests": 8, "max_guests": 10})
    assert ok.status_code == 201


def test_max_guests_cannot_be_below_expected():
    owner, box_id = demo_owner(palcos.app)
    listing(owner, box_id, "2027-08-02")
    renter = signup(palcos.app)
    r = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2027-08-02",
                                            "expected_guests": 6, "max_guests": 4})
    assert r.status_code == 400
