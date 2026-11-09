"""Deposit holds placed close to the event, and the cancellation penalty when
the balance was never paid (docs/adr/0002 amendments)."""
import uuid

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


def booking(world, date):
    owner, box_id, renter = world
    listing(owner, box_id, date, 1000.0)
    return accepted_request(renter, owner, box_id, date)


def stored(rid):
    palcos.db_session.expire_all()
    return palcos.db_session.get(RentRequest, rid)


def test_deposit_is_held_two_days_before_the_event_not_at_payment(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-12")  # 6 days out: paid in full now
    renter.post(f"/api/requests/{rid}/checkout")
    d = stored(rid).payment["deposit"]
    assert d["status"] == "pending" and d["hold_due_at"].startswith("2026-11-10")
    freeze(monkeypatch, at(2026, 11, 9))
    runner.hold_deposits()  # other tests may leave bookings due; only this one matters
    assert stored(rid).payment["deposit"]["status"] == "pending"
    freeze(monkeypatch, at(2026, 11, 10, 1))
    runner.hold_deposits()
    assert stored(rid).payment["deposit"]["status"] == "authorized"


def test_deposit_is_held_immediately_when_the_event_is_already_close(world):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-07")
    renter.post(f"/api/requests/{rid}/checkout")
    assert stored(rid).payment["deposit"]["status"] == "authorized"


def test_declined_deposit_hold_is_retried_until_the_event(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-12")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 11, 10, 1))
    monkeypatch.setattr(payments, "hold_deposit", lambda *a, **k: {"intent_id": None, "status": "card_declined"})
    runner.hold_deposits()
    d = stored(rid).payment["deposit"]
    assert d["status"] == "pending" and d["last_failure"] == "card_declined"
    monkeypatch.setattr(payments, "hold_deposit", lambda *a, **k: {"intent_id": f"pi_dep_{uuid.uuid4().hex[:8]}", "status": "authorized"})
    runner.hold_deposits()
    assert stored(rid).payment["deposit"]["status"] == "authorized"


def test_balance_path_also_holds_the_deposit_late(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 12, 13))
    runner.collect_balances()
    p = stored(rid)
    assert p.status == "paid" and p.payment["deposit"]["status"] == "pending"
    freeze(monkeypatch, at(2026, 12, 18, 6))
    runner.hold_deposits()
    assert stored(rid).payment["deposit"]["status"] == "authorized"


def test_unpaid_balance_costs_the_same_as_a_late_cancellation(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")  # fee: 200 paid
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *a, **k: {"intent_id": None, "status": "card_declined"})
    freeze(monkeypatch, at(2026, 12, 13))
    runner.collect_balances()
    freeze(monkeypatch, at(2026, 12, 17))
    # the deadline cancellation charges the 300 difference up to the 50% late penalty
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *a, **k: {"intent_id": f"pi_pen_{uuid.uuid4().hex[:8]}", "status": "succeeded"})
    runner.cancel_unpaid_balances()
    p = stored(rid).payment
    assert p["kept_total"] == 500 and p["paid_total"] == 500 and p["refunded_total"] == 0
    assert [c["kind"] for c in p["charges"]] == ["reservation", "penalty"]


def test_penalty_that_cannot_be_charged_is_recorded_as_owed(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *a, **k: {"intent_id": None, "status": "card_declined"})
    freeze(monkeypatch, at(2026, 12, 13))
    runner.collect_balances()
    freeze(monkeypatch, at(2026, 12, 17))
    runner.cancel_unpaid_balances()
    p = stored(rid).payment
    assert p["kept_total"] == 200 and p["penalty_owed"] == 300 and p["penalty_failure"] == "card_declined"


def test_renter_cancelling_late_with_only_the_fee_paid_also_pays_the_difference(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 12, 14))
    preview = my_request(renter, rid)["cancellation"]
    assert preview["rule"] == "late" and preview["kept"] == 200 and preview["penalty_due"] == 300
    r = renter.post(f"/api/requests/{rid}/cancel", json={})
    assert r.get_json()["payment"]["kept_total"] == 500


def test_owner_cancelling_never_charges_a_penalty(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 12, 14))
    r = owner.post(f"/api/requests/{rid}/cancel", json={})
    p = r.get_json()["payment"]
    assert p["kept_total"] == 0 and p["refunded_total"] == 200 and "penalty_owed" not in p
