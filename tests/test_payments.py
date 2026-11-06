"""The payment lifecycle, against simulated Stripe unless a test says otherwise."""
import datetime
import uuid

import pytest

import app as palcos
import payments
from db import db_session
from models import Stadium

engine = palcos.engine


def email():
    return f"{uuid.uuid4().hex}@example.com"


def in_days(days):
    return (datetime.date.fromisoformat(payments.today())
            + datetime.timedelta(days=days)).isoformat()


def published_box(date, price=10000):
    owner = engine.create_account("Dueña Prueba", email(), "password-123", "")
    engine.set_owner_status(owner.id, "verified", "Prueba.")
    stadium = db_session.query(Stadium).first()
    box = engine.create_private_box(owner.id, stadium.id, capacity=10)
    engine.add_listing(box.id, date, price)
    return box


def renter():
    return engine.create_account("Renta Prueba", email(), "password-123", "", {"instagram": "@r"})


def request_for(box, date, who=None):
    return engine.create_rent_request(
        (who or renter()).id, box.id, date, event_type="Corporativo",
        expected_guests=4, max_guests=6, needs_catering=False)


def accepted(days=30, price=10000):
    date = in_days(days)
    request = request_for(published_box(date, price), date)
    return engine.accept_booking(request.id)


@pytest.fixture(autouse=True)
def rollback():
    yield
    db_session.rollback()


# Production without Stripe -------------------------------------------------

def test_development_simulates_the_payment():
    request = accepted(days=3)
    url, request = engine.start_checkout(request.id)
    assert url is None
    assert request.status == "paid"


def test_production_without_stripe_refuses_to_charge(monkeypatch):
    request = accepted(days=3)
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(payments.PaymentError):
        engine.start_checkout(request.id)
    assert request.status == "accepted"
    assert not (request.payment or {}).get("charges")


def test_production_without_stripe_refuses_legacy_payment(monkeypatch):
    request = accepted(days=3)
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(payments.PaymentError):
        engine.submit_payment(request.id, "simulated", "tok", 100, 20)


def test_production_without_stripe_refuses_the_balance(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(payments.PaymentError):
        payments.charge_saved_card("cus", "pm", 100, "Saldo", "request", "balance")


def test_preview_still_simulates(monkeypatch):
    request = accepted(days=3)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert engine.start_checkout(request.id)[1].status == "paid"
