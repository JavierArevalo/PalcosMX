"""An accepted request must be paid within a window or it expires."""
import datetime

import pytest

import app as palcos
import payments
import runner
from models import RentRequest
from tests.helpers import at, freeze, signup, demo_owner, listing, accepted_request, my_request

TODAY = at(2026, 11, 6)


@pytest.fixture
def world(monkeypatch):
    freeze(monkeypatch, TODAY)
    owner, box_id = demo_owner(palcos.app)
    renter = signup(palcos.app)
    return owner, box_id, renter


def stored(rid):
    palcos.db_session.expire_all()
    return palcos.db_session.get(RentRequest, rid)


def test_pay_by_is_48h_for_far_events_and_24h_near_the_event():
    far = payments.pay_by("2026-12-20", at(2026, 11, 6))
    near = payments.pay_by("2026-11-10", at(2026, 11, 6))
    on_the_day = payments.pay_by("2026-11-07", at(2026, 11, 6, 20))
    assert far == at(2026, 11, 8) and near == at(2026, 11, 7)
    assert on_the_day == payments.event_start("2026-11-07")  # never after the event starts


def test_acceptance_records_the_deadline_and_expires_unpaid(world, monkeypatch):
    owner, box_id, renter = world
    listing(owner, box_id, "2026-12-20")
    rid = accepted_request(renter, owner, box_id, "2026-12-20")
    assert my_request(renter, rid)["payment"]["pay_by"].startswith("2026-11-08T12:00")

    freeze(monkeypatch, at(2026, 11, 7, 11))
    assert runner.remind_unpaid_acceptances() == 0
    freeze(monkeypatch, at(2026, 11, 7, 13))
    assert runner.remind_unpaid_acceptances() >= 1
    assert stored(rid).payment["pay_reminder_sent_at"]
    assert runner.remind_unpaid_acceptances() == 0  # only once

    freeze(monkeypatch, at(2026, 11, 8, 11))
    assert runner.expire_unpaid_acceptances() == 0
    freeze(monkeypatch, at(2026, 11, 8, 13))
    assert runner.expire_unpaid_acceptances() >= 1
    r = stored(rid)
    assert r.status == "rejected" and "plazo" in r.reject_reason
    assert renter.post(f"/api/requests/{rid}/checkout").status_code == 400


def test_paying_in_time_keeps_the_booking(world, monkeypatch):
    owner, box_id, renter = world
    listing(owner, box_id, "2026-12-21")
    rid = accepted_request(renter, owner, box_id, "2026-12-21")
    freeze(monkeypatch, at(2026, 11, 7))
    assert renter.post(f"/api/requests/{rid}/checkout").get_json()["request"]["status"] == "reserved"
    freeze(monkeypatch, at(2026, 11, 9))
    runner.expire_unpaid_acceptances()
    assert stored(rid).status == "reserved"


def test_a_renter_mid_checkout_is_not_expired_under_them(world, monkeypatch):
    owner, box_id, renter = world
    listing(owner, box_id, "2026-12-22")
    rid = accepted_request(renter, owner, box_id, "2026-12-22")
    r = stored(rid)
    r.payment = {**r.payment, "checkout_session_id": "cs_open", "checkout_kind": "reservation"}
    palcos.db_session.commit()
    freeze(monkeypatch, at(2026, 11, 9))
    runner.expire_unpaid_acceptances()
    assert stored(rid).status == "accepted"


def test_past_events_cannot_be_paid(world, monkeypatch):
    owner, box_id, renter = world
    listing(owner, box_id, "2026-11-08")
    rid = accepted_request(renter, owner, box_id, "2026-11-08")
    freeze(monkeypatch, at(2026, 11, 8, 1))
    r = renter.post(f"/api/requests/{rid}/checkout")
    assert r.status_code == 400 and "ya pasó" in r.get_json()["error"]
