"""The payment lifecycle, against simulated Stripe unless a test says otherwise."""
import pytest

import payments
from db import db_session
from factories import accepted, engine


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
