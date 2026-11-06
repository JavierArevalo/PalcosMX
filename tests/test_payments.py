"""The money lifecycle (docs/adr/0002) in simulated mode, with the clock
pinned through payments.now."""
import pytest

import app as palcos
import payments
import runner
from models import RentRequest
from tests.helpers import at, freeze, signup, demo_owner, listing, accepted_request, my_request, REQUEST

TODAY = at(2026, 11, 6)


@pytest.fixture
def world(monkeypatch):
    freeze(monkeypatch, TODAY)
    owner, box_id = demo_owner(palcos.app)
    renter = signup(palcos.app)
    return owner, box_id, renter


def booking(world, date, price=1000.0):
    owner, box_id, renter = world
    listing(owner, box_id, date, price)
    return accepted_request(renter, owner, box_id, date)


def stored(rid):
    palcos.db_session.expire_all()
    return palcos.db_session.get(RentRequest, rid)


# --- plan -----------------------------------------------------------------

def test_far_out_events_pay_a_reservation_fee_now(world):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    plan = my_request(renter, rid)["payment_plan"]
    assert plan["mode"] == "reservation" and plan["charge_now"] == 200 and plan["balance"] == 800
    assert plan["balance_due_at"].startswith("2026-12-13")


def test_near_events_pay_in_full(world):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    assert my_request(renter, rid)["payment_plan"]["mode"] == "full"


def test_checkout_needs_an_accepted_request(world):
    owner, box_id, renter = world
    listing(owner, box_id, "2026-12-20")
    r = renter.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2026-12-20"})
    assert renter.post(f"/api/requests/{r.get_json()['id']}/checkout").status_code == 400


# --- reservation -> balance -> deposit --------------------------------------

def test_reservation_locks_the_date_and_balance_settles_later(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    r = renter.post(f"/api/requests/{rid}/checkout")
    assert r.status_code == 200 and r.get_json()["request"]["status"] == "reserved"
    assert stored(rid).payment["paid_total"] == 200
    other = signup(palcos.app, name="Bob")
    assert other.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2026-12-20"}).status_code == 400

    freeze(monkeypatch, at(2026, 12, 13))
    assert runner.collect_balances() >= 1
    p = stored(rid)
    assert p.status == "paid" and p.payment["paid_total"] == 1000 and p.payment["balance_status"] == "paid"


def test_declined_balance_gets_a_grace_period_then_cancels(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *a, **k: {"intent_id": None, "status": "card_declined"})
    freeze(monkeypatch, at(2026, 12, 13))
    runner.collect_balances()
    assert stored(rid).payment["balance_status"] == "action_required"
    assert my_request(renter, rid)["status"] == "reserved"
    assert runner.cancel_unpaid_balances() == 0
    freeze(monkeypatch, at(2026, 12, 17))
    assert runner.cancel_unpaid_balances() == 1
    p = stored(rid)
    assert p.status == "cancelled" and p.payment["refunded_total"] == 0


def test_renter_can_pay_a_declined_balance_by_card(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *a, **k: {"intent_id": None, "status": "card_declined"})
    freeze(monkeypatch, at(2026, 12, 13))
    runner.collect_balances()
    r = renter.post(f"/api/requests/{rid}/checkout")
    assert r.status_code == 200 and r.get_json()["request"]["status"] == "paid"


# --- cancellations ----------------------------------------------------------

def test_renter_cancelling_early_keeps_only_the_fee(world):
    owner, box_id, renter = world
    rid = booking(world, "2026-12-20")
    renter.post(f"/api/requests/{rid}/checkout")
    preview = my_request(renter, rid)["cancellation"]
    assert preview == {"refund": 0, "kept": 200, "penalty_due": 0, "rule": "early",
                       "text": payments.policy_text("early")}
    r = renter.post(f"/api/requests/{rid}/cancel", json={})
    assert r.status_code == 200 and r.get_json()["status"] == "cancelled"
    history = next(b for b in owner.get("/api/my/boxes").get_json() if b["id"] == box_id)["booking_history"]
    assert all(b["date"] != "2026-12-20" for b in history)


@pytest.mark.parametrize("when,rule,refund", [
    (at(2026, 11, 7), "late", 500),
    (at(2026, 11, 9, 20), "last_minute", 0),
])
def test_renter_cancelling_inside_the_window(world, monkeypatch, when, rule, refund):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, when)
    preview = my_request(renter, rid)["cancellation"]
    assert preview["rule"] == rule and preview["refund"] == refund
    r = renter.post(f"/api/requests/{rid}/cancel", json={})
    assert r.get_json()["payment"]["refunded_total"] == refund


def test_owner_cancelling_refunds_everything_and_releases_the_deposit(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    freeze(monkeypatch, at(2026, 11, 9))  # within two days: the hold is placed at payment
    renter.post(f"/api/requests/{rid}/checkout")
    assert stored(rid).payment["deposit"]["status"] == "authorized"
    r = owner.post(f"/api/requests/{rid}/cancel", json={"reason": "Mantenimiento"})
    p = r.get_json()["payment"]
    assert r.status_code == 200
    assert p["refunded_total"] == 1000 and p["kept_total"] == 0 and p["deposit"]["status"] == "released"


def test_cutoffs_are_measured_in_mexico_city(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    # 47 hours before midnight in Mexico City is last minute; counted from
    # midnight UTC it would be 53 hours and read as merely late.
    freeze(monkeypatch, at(2026, 11, 8, 1))
    assert my_request(renter, rid)["cancellation"]["rule"] == "last_minute"


# --- deposit -----------------------------------------------------------------

def test_owner_claims_part_of_the_deposit_after_the_event(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    assert owner.post(f"/api/requests/{rid}/deposit/claim", json={"amount": 50, "reason": "x"}).status_code == 400
    freeze(monkeypatch, at(2026, 11, 8, 1))
    runner.hold_deposits()
    freeze(monkeypatch, at(2026, 11, 11))
    assert owner.post(f"/api/requests/{rid}/deposit/claim", json={"amount": 500, "reason": "x"}).status_code == 400
    r = owner.post(f"/api/requests/{rid}/deposit/claim", json={"amount": 50, "reason": "Vaso roto", "evidence": ["foto"]})
    assert r.status_code == 200
    assert r.get_json()["payment"]["deposit"]["status"] == "captured"
    assert r.get_json()["payment"]["deposit"]["captured_amount"] == 50


def test_unclaimed_deposits_are_released_by_the_runner(world, monkeypatch):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 11, 8, 1))
    runner.hold_deposits()
    freeze(monkeypatch, at(2026, 11, 11))
    runner.release_deposits()
    assert stored(rid).payment["deposit"]["status"] == "authorized"
    freeze(monkeypatch, at(2026, 11, 13))
    runner.release_deposits()
    assert stored(rid).payment["deposit"]["status"] == "released"


# --- confirmation is idempotent ----------------------------------------------

def test_confirming_twice_is_harmless(world):
    owner, box_id, renter = world
    rid = booking(world, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    r = renter.post(f"/api/requests/{rid}/checkout/confirm", json={"session_id": "anything"})
    assert r.status_code == 200 and r.get_json()["status"] == "paid"
    assert stored(rid).payment["paid_total"] == 1000
