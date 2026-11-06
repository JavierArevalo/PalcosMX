"""
ledger.py
The record of every money movement, one row per event (payment_transactions).
RentRequest.payment holds a booking's current state; this table is the
history to audit and reconcile against Stripe. Rows join the request's
transaction, so they commit or roll back together with the booking.
"""
from decimal import Decimal
from typing import Optional

from sqlalchemy import select

import payments
from db import db_session
from models import PaymentTransaction, RentRequest

UNAPPLIED = "unapplied"


def _find(provider_id: str, **filters) -> Optional[PaymentTransaction]:
    return db_session.scalars(select(PaymentTransaction).filter_by(
        provider_id=provider_id, **filters)).first()


def record(request: RentRequest, kind: str, amount: float, provider_id: Optional[str] = None,
           status: str = "succeeded", note: str = "") -> PaymentTransaction:
    """Add a row. A payment first seen as unapplied is completed in place,
    so one Stripe charge never counts twice."""
    value = Decimal(str(payments.money(amount)))
    row = _find(provider_id, status=UNAPPLIED) if provider_id else None
    if row is None:
        row = PaymentTransaction(
            rent_request_id=request.id, renter_id=request.renter_id, box_id=request.box_id,
            currency=payments.CURRENCY,
            provider="stripe" if payments.is_configured() else "simulated",
            provider_id=provider_id)
        db_session.add(row)
    row.kind, row.amount, row.status, row.note = kind, value, status, note
    db_session.flush()
    return row


def record_unapplied(request_id: str, session) -> None:
    """Stripe says this Checkout was paid. If no booking took the money, keep
    the payment on record so it can be refunded rather than lost."""
    request = db_session.get(RentRequest, request_id)
    intent_id = session["payment_intent"]
    if (request is None or session["payment_status"] != "paid" or not intent_id
            or _find(intent_id) is not None):
        return
    record(request, "checkout", session["amount_total"] / 100, intent_id, status=UNAPPLIED,
           note=f"Checkout {session['id']} was paid but no booking applied it.")
