"""
payments.py
Stripe integration for the booking payment step (roadmap Screen 5).

Flow (hosted Stripe Checkout):
  1. start_checkout(): create a Checkout Session for the listing price in
     MXN. The card is saved to a Stripe Customer (setup_future_usage) so the
     deposit can be authorized afterwards. The renter is redirected to
     Stripe and comes back to /mis-reservas.
  2. confirm_checkout(): called when the renter returns (and again by the
     webhook, if configured). Verifies with Stripe that the session is paid,
     then authorizes the deposit as a separate uncaptured PaymentIntent
     (a hold on the saved card) and returns the details the engine records
     on the rent request. Idempotent: a session confirmed twice yields the
     same result.
  3. release_deposit() / capture_deposit(): cancel or capture the hold.

If STRIPE_SECRET_KEY isn't set, Stripe is "not configured" and the app
keeps the previous simulated payment flow (the renter self-reports the
payment), same pattern as notifications.py without a Resend key.

Caveat worth knowing: a card authorization expires after about 7 days.
For events further out than that the deposit hold lapses before the visit;
a real deployment would re-authorize closer to the date or charge the
deposit and refund it. Out of scope for the prototype.
"""
from __future__ import annotations

import os
from typing import Optional

import stripe
from dotenv import load_dotenv

load_dotenv()  # same local-dev convenience as db.py; harmless if already loaded

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5050").rstrip("/")

CURRENCY = "mxn"
DEPOSIT_RATE = 0.20  # deposit held on top of the price


def is_configured() -> bool:
    return bool(stripe.api_key)


def deposit_for(price: float) -> float:
    return round(price * DEPOSIT_RATE, 2)


def _cents(amount: float) -> int:
    return int(round(amount * 100))


class PaymentError(ValueError):
    """Stripe refused or the session isn't in the expected state. Message is
    safe to show to the renter."""


def start_checkout(rent_request, renter, box, stadium_name: str) -> dict:
    """Create a Checkout Session for the listing price. Returns
    {"url", "checkout_session_id", "customer_id"}."""
    customer_id = _customer_id_for(renter)
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            customer=customer_id,
            line_items=[{
                "quantity": 1,
                "price_data": {
                    "currency": CURRENCY,
                    "unit_amount": _cents(rent_request.price),
                    "product_data": {
                        "name": f"Palco en {stadium_name} · {rent_request.date}",
                        "description": (box.description or "Suite privada")
                        + (f" · {box.location_in_stadium}" if box.location_in_stadium else ""),
                    },
                },
            }],
            # Save the card so the deposit can be authorized right after.
            payment_intent_data={
                "setup_future_usage": "off_session",
                "metadata": {"request_id": rent_request.id, "kind": "rent"},
            },
            metadata={"request_id": rent_request.id},
            client_reference_id=rent_request.id,
            success_url=(f"{APP_BASE_URL}/mis-reservas?checkout=success"
                         f"&request={rent_request.id}&session_id={{CHECKOUT_SESSION_ID}}"),
            cancel_url=f"{APP_BASE_URL}/mis-reservas?checkout=cancel&request={rent_request.id}",
            locale="es-419",
        )
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo iniciar el pago: {e.user_message or e}") from e
    return {"url": session.url, "checkout_session_id": session.id, "customer_id": customer_id}


def confirm_checkout(checkout_session_id: str, rent_request) -> Optional[dict]:
    """Verify the session with Stripe. Returns the payment details to store
    once paid, or None if the renter hasn't completed payment yet."""
    try:
        session = stripe.checkout.Session.retrieve(checkout_session_id)
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo verificar el pago: {e.user_message or e}") from e

    # StripeObject supports [] and `in`, not dict.get().
    meta = session.metadata or {}
    if ("request_id" not in meta) or meta["request_id"] != rent_request.id:
        raise PaymentError("La sesión de pago no corresponde a esta solicitud.")
    if session.payment_status != "paid":
        return None

    payment_intent_id = session.payment_intent
    amount = session.amount_total / 100
    deposit = deposit_for(rent_request.price)
    deposit_intent_id, deposit_status = _authorize_deposit(
        session.customer, payment_intent_id, deposit, rent_request.id)

    return {
        "provider": "stripe",
        "token": payment_intent_id,
        "checkout_session_id": session.id,
        "customer_id": session.customer,
        "amount": amount,
        "currency": CURRENCY,
        "deposit": deposit,
        "deposit_intent_id": deposit_intent_id,
        "deposit_status": deposit_status,
    }


def _authorize_deposit(customer_id: str, rent_intent_id: str, deposit: float,
                       request_id: str) -> tuple[Optional[str], str]:
    """Place a manual-capture hold for the deposit on the card used at
    checkout. Best effort: the rent is already paid, so a failed hold is
    recorded rather than failing the booking."""
    if deposit <= 0:
        return None, "not_required"
    try:
        rent_intent = stripe.PaymentIntent.retrieve(rent_intent_id)
        hold = stripe.PaymentIntent.create(
            amount=_cents(deposit),
            currency=CURRENCY,
            customer=customer_id,
            payment_method=rent_intent.payment_method,
            off_session=True,
            confirm=True,
            capture_method="manual",
            description=f"Depósito en garantía · solicitud {request_id}",
            metadata={"request_id": request_id, "kind": "deposit"},
            idempotency_key=f"deposit-{request_id}",
        )
        return hold.id, "authorized" if hold.status == "requires_capture" else hold.status
    except stripe.StripeError as e:
        print(f"[palcos] Deposit hold failed for request {request_id}: {e}")
        return None, "failed"


def release_deposit(deposit_intent_id: str) -> str:
    try:
        return stripe.PaymentIntent.cancel(deposit_intent_id).status
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo liberar el depósito: {e.user_message or e}") from e


def capture_deposit(deposit_intent_id: str) -> str:
    try:
        return stripe.PaymentIntent.capture(deposit_intent_id).status
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo cobrar el depósito: {e.user_message or e}") from e


def parse_webhook(payload: bytes, signature: str):
    """Verify and parse a webhook event. Raises PaymentError if the
    signature is invalid or no webhook secret is configured."""
    if not WEBHOOK_SECRET:
        raise PaymentError("Webhook not configured")
    try:
        return stripe.Webhook.construct_event(payload, signature, WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError) as e:
        raise PaymentError("Invalid webhook signature") from e


def _customer_id_for(renter) -> str:
    """Reuse the Stripe Customer stored on the account, or create one. The
    id is kept in User.payment_method (the existing 3rd-party-token slot)."""
    pm = renter.payment_method or {}
    if pm.get("provider") == "stripe" and str(pm.get("token", "")).startswith("cus_"):
        return pm["token"]
    try:
        customer = stripe.Customer.create(
            email=renter.email, name=renter.name,
            metadata={"user_id": renter.id},
        )
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo iniciar el pago: {e.user_message or e}") from e
    renter.connect_payment_method("stripe", customer.id)
    return customer.id
