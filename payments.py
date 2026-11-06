"""
payments.py
Stripe integration and the money rules of a booking. PalcosMX is the
escrow: every charge lands in the platform's Stripe balance, the owner is
paid out later (Stripe Connect, not built yet), and refunds come out of
that balance.

Payment plan (see plan_for):
  - Event more than RESERVATION_WINDOW_DAYS away: the renter pays a
    reservation fee (RESERVATION_FEE_RATE of the price) now through
    Stripe Checkout and the card is saved. The balance is charged to the
    saved card automatically when the event is RESERVATION_WINDOW_DAYS
    away (runner.collect_balances). The fee is what the renter loses if
    they cancel early.
  - Event within the window: the full price is charged now.
  - Damage deposit: DEPOSIT_RATE of the price, held as an uncaptured
    PaymentIntent DEPOSIT_HOLD_DAYS_BEFORE days before the event (or at
    payment time if that is closer), by runner.hold_deposits. Card
    authorizations expire after ~7 days, so holding this late keeps the
    hold alive through the event and the owner's claim window. Released
    by the runner DEPOSIT_RELEASE_DAYS after the event unless claimed.

Cancellation policy (see refund_for):
  - By the renter, more than RESERVATION_WINDOW_DAYS before: the
    reservation fee is kept, anything else paid is refunded.
  - By the renter, within the window but more than LAST_MINUTE_HOURS
    before: LATE_CANCEL_KEEP_RATE of the price is kept.
  - By the renter, within LAST_MINUTE_HOURS: nothing is refunded.
  - By the owner, any time: everything is refunded.
  The amount kept is a share of the price, not of what was paid: if the
  renter has only paid the reservation fee (the balance failed or was
  never collected), the difference is charged to the saved card as a
  penalty, or recorded as owed when the card declines. Otherwise letting
  the balance fail would be cheaper than cancelling. The deposit hold is
  always released on cancellation.

If STRIPE_SECRET_KEY isn't set, Stripe is "not configured": every call
here returns simulated results so the whole lifecycle still works in
local dev (same pattern as notifications.py without a Resend key).
"""
from __future__ import annotations

import datetime
import os
import secrets
from typing import Optional
from zoneinfo import ZoneInfo

import stripe
from dotenv import load_dotenv

import security

load_dotenv()  # same local-dev convenience as db.py; harmless if already loaded

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")


def _base_url() -> str:
    """Where Stripe sends the renter back. On a Vercel preview the branch
    URL wins over APP_BASE_URL, which points at the live site; otherwise
    the checkout would return to production."""
    if os.environ.get("VERCEL_ENV") == "preview" and os.environ.get("VERCEL_BRANCH_URL"):
        return "https://" + os.environ["VERCEL_BRANCH_URL"]
    return os.environ.get("APP_BASE_URL", "http://localhost:5050").rstrip("/")


APP_BASE_URL = _base_url()

CURRENCY = "mxn"

# --- policy knobs -----------------------------------------------------------
RESERVATION_WINDOW_DAYS = 7      # full payment is due this many days before the event
RESERVATION_FEE_RATE = 0.20      # paid up front when the event is further out than the window
DEPOSIT_RATE = 0.20              # damage deposit held on the card once fully paid
LATE_CANCEL_KEEP_RATE = 0.50     # kept when the renter cancels inside the window
LAST_MINUTE_HOURS = 48           # no refund at all inside this
BALANCE_GRACE_DAYS = 3           # after balance_due_at, the renter has this long to fix a failed charge
DEPOSIT_HOLD_DAYS_BEFORE = 2     # the deposit hold is placed this close to the event
PAY_WINDOW_HOURS = 48            # after acceptance, the renter has this long to pay
PAY_WINDOW_NEAR_HOURS = 24       # ...or this long when the event is inside the reservation window
CLAIM_RESPONSE_HOURS = 72        # the renter may answer a deposit claim this long after it is made
ADMIN_EMAIL = os.environ.get("PALCOS_ADMIN_EMAIL", "")  # gets dispute and claim-response alerts
DEPOSIT_RELEASE_DAYS = 2         # days after the event before an unclaimed deposit is released
PLATFORM_FEE_RATE = 0.15         # platform's cut of the price (owner gets the rest)


def is_configured() -> bool:
    return bool(stripe.api_key)


def require_real_payments() -> None:
    """Simulated payments are for development. In production, an unconfigured
    Stripe must stop the payment, not mark a booking paid for free."""
    if not is_configured() and security.is_production():
        raise PaymentError("Los pagos con tarjeta aún no están disponibles.")


def money(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def _cents(amount: float) -> int:
    return int(round(amount * 100))


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


EVENT_TZ = ZoneInfo("America/Mexico_City")


def today() -> str:
    """Today's date in Mexico, as listings store it (YYYY-MM-DD)."""
    return now().astimezone(EVENT_TZ).date().isoformat()


def event_start(date_str: str) -> datetime.datetime:
    """Events are dated, not timed. The 7-day and 48-hour cutoffs are
    measured from the start of that day in Mexico City (the venues' time
    zone), not from midnight UTC, which is 6 hours earlier."""
    return datetime.datetime.combine(datetime.date.fromisoformat(date_str),
                                     datetime.time.min, tzinfo=EVENT_TZ)


class PaymentError(ValueError):
    """Stripe refused or something isn't in the expected state. The
    message is safe to show to the user."""


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------

def plan_for(price: float, event_date: str, at: Optional[datetime.datetime] = None) -> dict:
    """What to charge now and what later, for a booking paid at `at`."""
    at = at or now()
    start = event_start(event_date)
    window = datetime.timedelta(days=RESERVATION_WINDOW_DAYS)
    deposit = money(price * DEPOSIT_RATE)
    fee = money(price * RESERVATION_FEE_RATE)
    if start - at > window:
        due = start - window
        return {
            "mode": "reservation",
            "charge_now": fee,
            "reservation_fee": fee,
            "balance": money(price - fee),
            "balance_due_at": due.isoformat(),
            "balance_deadline": (due + datetime.timedelta(days=BALANCE_GRACE_DAYS)).isoformat(),
            "deposit": deposit,
        }
    return {
        "mode": "full",
        "charge_now": money(price),
        "reservation_fee": fee,
        "balance": 0.0,
        "balance_due_at": None,
        "balance_deadline": None,
        "deposit": deposit,
    }


def pay_by(event_date: str, accepted_at: Optional[datetime.datetime] = None) -> datetime.datetime:
    """When an accepted request must be paid by: 48 h after acceptance,
    24 h when the event is close, and never later than the event itself.
    Past it the acceptance expires and the owner can accept someone else."""
    accepted_at = accepted_at or now()
    start = event_start(event_date)
    hours = (PAY_WINDOW_NEAR_HOURS if start - accepted_at <= datetime.timedelta(days=RESERVATION_WINDOW_DAYS)
             else PAY_WINDOW_HOURS)
    return min(accepted_at + datetime.timedelta(hours=hours), start)


def refund_for(price: float, paid_total: float, reservation_fee: float, event_date: str,
               cancelled_by: str, at: Optional[datetime.datetime] = None) -> dict:
    """How much of `paid_total` goes back to the renter on cancellation."""
    at = at or now()
    until = event_start(event_date) - at
    if cancelled_by == "owner":
        owed, rule = 0.0, "owner_cancelled"
    elif until <= datetime.timedelta(hours=LAST_MINUTE_HOURS):
        owed, rule = price, "last_minute"
    elif until <= datetime.timedelta(days=RESERVATION_WINDOW_DAYS):
        owed, rule = money(price * LATE_CANCEL_KEEP_RATE), "late"
    else:
        owed, rule = reservation_fee, "early"
    kept = money(min(paid_total, owed))
    return {
        "refund": money(paid_total - kept),
        "kept": kept,
        # What the policy says the renter owes beyond what they have paid
        # (only when the balance was never collected). Charged on cancel.
        "penalty_due": money(max(0.0, owed - paid_total)),
        "rule": rule,
        "text": policy_text(rule),
    }


def policy_text(rule: str) -> str:
    return {
        "early": f"Más de {RESERVATION_WINDOW_DAYS} días antes del evento se retiene el anticipo de reservación.",
        "late": f"Dentro de los {RESERVATION_WINDOW_DAYS} días previos al evento se retiene el {int(LATE_CANCEL_KEEP_RATE * 100)}% del precio.",
        "last_minute": f"A menos de {LAST_MINUTE_HOURS} horas del evento no hay reembolso.",
        "owner_cancelled": "El propietario canceló: se reembolsa todo lo pagado.",
    }[rule]


# ---------------------------------------------------------------------------
# Stripe calls (each has a simulated twin when Stripe isn't configured)
# ---------------------------------------------------------------------------

def _sim_id(prefix: str) -> str:
    return f"{prefix}_sim_{secrets.token_hex(6)}"


def start_checkout(rent_request, renter, box, stadium_name: str, amount: float, label: str) -> dict:
    """Hosted Checkout Session for `amount`. The card is saved to the
    customer so later charges (balance, deposit hold) can run off-session.
    Returns {"url", "checkout_session_id", "customer_id"}; url is None when
    simulated (the caller then treats the charge as done)."""
    require_real_payments()
    customer_id = customer_id_for(renter)
    if not is_configured():
        return {"url": None, "checkout_session_id": _sim_id("cs"), "customer_id": customer_id}
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            customer=customer_id,
            line_items=[{
                "quantity": 1,
                "price_data": {
                    "currency": CURRENCY,
                    "unit_amount": _cents(amount),
                    "product_data": {
                        "name": f"{label} · Palco en {stadium_name} · {rent_request.date}",
                        "description": (box.description or "Suite privada")
                        + (f" · {box.location_in_stadium}" if box.location_in_stadium else ""),
                    },
                },
            }],
            payment_intent_data={
                "setup_future_usage": "off_session",
                "metadata": {"request_id": rent_request.id, "kind": "checkout"},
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
    """Verify a session with Stripe. Returns {"intent_id", "amount",
    "payment_method_id", "customer_id"} once paid, or None if not yet.
    `amount` is None when simulated (the caller knows what was due)."""
    require_real_payments()
    if not is_configured():
        return {"intent_id": _sim_id("pi"), "amount": None, "payment_method_id": _sim_id("pm"),
                "customer_id": (rent_request.payment or {}).get("customer_id")}
    try:
        session = stripe.checkout.Session.retrieve(checkout_session_id, expand=["payment_intent"])
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo verificar el pago: {e.user_message or e}") from e
    # StripeObject supports [] and `in`, not dict.get().
    meta = session.metadata or {}
    if ("request_id" not in meta) or meta["request_id"] != rent_request.id:
        raise PaymentError("La sesión de pago no corresponde a esta solicitud.")
    if session.payment_status != "paid":
        return None
    intent = session.payment_intent
    return {
        "intent_id": intent.id,
        "amount": session.amount_total / 100,
        "payment_method_id": intent.payment_method,
        "customer_id": session.customer,
    }


def expire_checkout(checkout_session_id: Optional[str]) -> str:
    """Close an open Checkout Session so the renter can't pay for something
    that is no longer theirs (a rejected request, a balance the runner is
    about to charge). Returns the session's resulting status: 'expired', or
    'complete' when the renter had already paid — the caller must then
    confirm (and possibly refund) that payment instead of ignoring it."""
    if not checkout_session_id:
        return "expired"
    if not is_configured():
        return "expired"
    try:
        stripe.checkout.Session.expire(checkout_session_id)
        return "expired"
    except stripe.InvalidRequestError:
        try:
            return stripe.checkout.Session.retrieve(checkout_session_id).status
        except stripe.StripeError as e:
            print(f"[palcos] Could not inspect checkout {checkout_session_id}: {e}")
            return "unknown"
    except stripe.StripeError as e:
        print(f"[palcos] Could not expire checkout {checkout_session_id}: {e}")
        return "unknown"


def charge_saved_card(customer_id: str, payment_method_id: str, amount: float,
                      description: str, request_id: str, kind: str) -> dict:
    """Charge the saved card off-session (the balance). Returns
    {"intent_id", "status"}; status is 'succeeded' or a failure code."""
    require_real_payments()
    if not is_configured():
        return {"intent_id": _sim_id("pi"), "status": "succeeded"}
    try:
        intent = stripe.PaymentIntent.create(
            amount=_cents(amount), currency=CURRENCY, customer=customer_id,
            payment_method=payment_method_id, off_session=True, confirm=True,
            description=description, metadata={"request_id": request_id, "kind": kind},
            idempotency_key=f"{kind}-{request_id}-{_cents(amount)}",
        )
        return {"intent_id": intent.id, "status": intent.status}
    except stripe.CardError as e:
        print(f"[palcos] Off-session charge declined for request {request_id}: {e.code}")
        return {"intent_id": None, "status": e.code or "card_declined"}
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo cobrar el saldo: {e.user_message or e}") from e


def deposit_hold_due(event_date: str) -> datetime.datetime:
    return event_start(event_date) - datetime.timedelta(days=DEPOSIT_HOLD_DAYS_BEFORE)


def hold_deposit(customer_id: str, payment_method_id: str, amount: float, request_id: str) -> dict:
    """Manual-capture hold for the damage deposit. Returns {"intent_id",
    "status"}: 'authorized', or a failure code. Best effort — the booking
    is already paid, so a failed hold is recorded, not fatal."""
    if amount <= 0:
        return {"intent_id": None, "status": "not_required"}
    if not is_configured():
        return {"intent_id": _sim_id("pi"), "status": "authorized"}
    try:
        hold = stripe.PaymentIntent.create(
            amount=_cents(amount), currency=CURRENCY, customer=customer_id,
            payment_method=payment_method_id, off_session=True, confirm=True,
            capture_method="manual",
            description=f"Depósito en garantía · solicitud {request_id}",
            metadata={"request_id": request_id, "kind": "deposit"},
            idempotency_key=f"deposit-{request_id}",
        )
        return {"intent_id": hold.id, "status": "authorized" if hold.status == "requires_capture" else hold.status}
    except stripe.StripeError as e:
        print(f"[palcos] Deposit hold failed for request {request_id}: {e}")
        return {"intent_id": None, "status": getattr(e, "code", None) or "failed"}


def release_deposit(deposit_intent_id: Optional[str]) -> None:
    if not is_configured() or not deposit_intent_id:
        return
    try:
        stripe.PaymentIntent.cancel(deposit_intent_id)
    except stripe.InvalidRequestError as e:
        # Already captured/cancelled/expired: nothing left to release.
        print(f"[palcos] Deposit {deposit_intent_id} not released: {e.user_message or e}")
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo liberar el depósito: {e.user_message or e}") from e


def capture_deposit(deposit_intent_id: str, amount: float) -> float:
    """Capture part (or all) of the hold. Returns the captured amount."""
    if not is_configured():
        return amount
    try:
        intent = stripe.PaymentIntent.capture(deposit_intent_id, amount_to_capture=_cents(amount))
        return intent.amount_received / 100
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo cobrar el depósito: {e.user_message or e}") from e


def refund(intent_id: str, amount: float, request_id: str, reason: str) -> dict:
    """Refund `amount` of a charge. Returns {"refund_id", "amount"}."""
    if amount <= 0:
        return {"refund_id": None, "amount": 0.0}
    if not is_configured():
        return {"refund_id": _sim_id("re"), "amount": amount}
    try:
        r = stripe.Refund.create(payment_intent=intent_id, amount=_cents(amount),
                                 metadata={"request_id": request_id, "reason": reason},
                                 idempotency_key=f"refund-{intent_id}-{_cents(amount)}")
        return {"refund_id": r.id, "amount": r.amount / 100}
    except stripe.StripeError as e:
        raise PaymentError(f"No se pudo reembolsar: {e.user_message or e}") from e


def parse_webhook(payload: bytes, signature: str):
    """Verify and parse a webhook event. Raises PaymentError if the
    signature is invalid or no webhook secret is configured."""
    if not WEBHOOK_SECRET:
        raise PaymentError("Webhook not configured")
    try:
        return stripe.Webhook.construct_event(payload, signature, WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError) as e:
        raise PaymentError("Invalid webhook signature") from e


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

def customer_id_for(renter) -> str:
    """Reuse the Stripe Customer stored on the account, or create one. The
    id is kept in User.payment_method (the existing 3rd-party-token slot)."""
    pm = renter.payment_method or {}
    if pm.get("provider") == "stripe" and str(pm.get("token", "")).startswith("cus_"):
        return pm["token"]
    if not is_configured():
        customer_id = _sim_id("cus")
    else:
        try:
            customer = stripe.Customer.create(email=renter.email, name=renter.name,
                                              metadata={"user_id": renter.id})
        except stripe.StripeError as e:
            raise PaymentError(f"No se pudo iniciar el pago: {e.user_message or e}") from e
        customer_id = customer.id
    renter.connect_payment_method("stripe", customer_id)
    return customer_id
