"""Every money movement leaves a row in payment_transactions."""
from decimal import Decimal

import pytest
from sqlalchemy import select

import ledger
import payments
from db import db_session
from factories import accepted, engine, in_days, published_box, request_for
from models import PaymentTransaction


@pytest.fixture(autouse=True)
def rollback():
    yield
    db_session.rollback()


def rows(request):
    """Accepts a request or its id: an API call ends the session it was loaded in."""
    return list(db_session.scalars(select(PaymentTransaction)
                                   .filter_by(rent_request_id=getattr(request, "id", request))
                                   .order_by(PaymentTransaction.created_at)))


def kinds(request):
    return [row.kind for row in rows(request)]


def test_full_payment_records_charge_and_deposit_hold():
    request = accepted(days=1, price=10000)  # within 2 days: the hold is placed at payment
    engine.start_checkout(request.id)
    by_kind = {row.kind: row for row in rows(request)}
    charge, hold = by_kind["full"], by_kind["deposit_hold"]
    assert (charge.amount, charge.status) == (Decimal("10000.00"), "succeeded")
    assert (hold.amount, hold.status) == (Decimal("2000.00"), "authorized")
    assert charge.renter_id == request.renter_id and charge.box_id == request.box_id
    assert charge.provider == "simulated" and charge.currency == "mxn"
    assert charge.provider_id == request.payment["charges"][0]["intent_id"]


def test_reservation_then_balance_by_card():
    request = accepted(days=30, price=10000)
    engine.start_checkout(request.id)
    assert kinds(request) == ["reservation"]
    assert rows(request)[0].amount == Decimal("2000.00")
    engine.start_checkout(request.id)
    # the deposit is held 2 days before the event, not when the balance lands
    assert sorted(kinds(request)) == ["balance", "reservation"]


def test_runner_balance_decline_then_success(monkeypatch):
    request = accepted(days=30, price=10000)
    engine.start_checkout(request.id)
    with monkeypatch.context() as patch:
        patch.setattr(payments, "charge_saved_card",
                      lambda *a: {"intent_id": None, "status": "card_declined"})
        engine.collect_balance(request.id)
    assert [r.status for r in rows(request) if r.kind == "balance"] == ["card_declined"]
    engine.collect_balance(request.id)
    assert sorted(r.status for r in rows(request) if r.kind == "balance") == [
        "card_declined", "succeeded"]


def test_owner_cancel_records_refund_and_deposit_release():
    request = accepted(days=1, price=10000)
    engine.start_checkout(request.id)
    engine.cancel_booking(request.id, "owner")
    refund = next(r for r in rows(request) if r.kind == "refund")
    assert refund.amount == Decimal("10000.00")
    assert refund.provider_id == request.payment["refunds"][0]["refund_id"]
    assert "deposit_release" in kinds(request)


def test_deposit_capture():
    request = accepted(days=1)
    engine.start_checkout(request.id)
    request.date = in_days(-1)
    engine.claim_deposit(request.id, 500, "Vidrio roto", ["foto"])
    capture = next(r for r in rows(request) if r.kind == "deposit_capture")
    assert (capture.amount, capture.note) == (Decimal("500.00"), "Vidrio roto")


def test_deposit_release():
    request = accepted(days=1)
    engine.start_checkout(request.id)
    engine.release_deposit(request.id)
    assert "deposit_release" in kinds(request)


def test_rollback_also_discards_the_row():
    request = accepted(days=3)
    request_id = request.id
    db_session.commit()
    engine.start_checkout(request_id)
    db_session.rollback()
    stored = db_session.scalars(select(PaymentTransaction).filter_by(rent_request_id=request_id))
    assert stored.all() == []


# Stripe webhook ------------------------------------------------------------

def webhook(client, monkeypatch, request_id, intent="pi_1"):
    session = {"id": "cs_1", "metadata": {"request_id": request_id}, "payment_intent": intent,
               "payment_status": "paid", "amount_total": 200000}
    monkeypatch.setattr(payments, "parse_webhook", lambda *a: {
        "type": "checkout.session.completed", "data": {"object": session}})
    return client.post("/api/stripe/webhook", data=b"{}")


def rejected_request():
    date = in_days(30)
    request = request_for(published_box(date), date)
    engine.reject_booking(request.id)
    db_session.commit()
    return request


def test_payment_with_no_booking_is_kept_on_record(client, monkeypatch):
    request_id = rejected_request().id
    assert webhook(client, monkeypatch, request_id).status_code == 200
    row = rows(request_id)[0]
    assert (row.kind, row.status, row.amount) == ("checkout", "unapplied", Decimal("2000.00"))
    assert row.provider_id == "pi_1"


def test_webhook_retries_do_not_duplicate(client, monkeypatch):
    request_id = rejected_request().id
    webhook(client, monkeypatch, request_id, intent="pi_retry")
    webhook(client, monkeypatch, request_id, intent="pi_retry")
    assert len(rows(request_id)) == 1


def test_unapplied_payment_becomes_the_charge_once_applied():
    request = rejected_request()
    ledger.record_unapplied(request.id, {
        "id": "cs_1", "payment_intent": "pi_2", "payment_status": "paid", "amount_total": 200000})
    ledger.record(request, "reservation", 2000, "pi_2")
    assert [(r.kind, r.status) for r in rows(request)] == [("reservation", "succeeded")]


def test_unpaid_session_is_not_recorded():
    request = rejected_request()
    ledger.record_unapplied(request.id, {
        "id": "cs_1", "payment_intent": None, "payment_status": "unpaid", "amount_total": 200000})
    assert rows(request) == []


def test_webhook_for_applied_payment_adds_nothing(client, monkeypatch):
    request = accepted(days=3)
    engine.start_checkout(request.id)
    db_session.commit()
    request_id, intent = request.id, request.payment["charges"][0]["intent_id"]
    before = len(rows(request_id))
    webhook(client, monkeypatch, request_id, intent=intent)
    assert len(rows(request_id)) == before
