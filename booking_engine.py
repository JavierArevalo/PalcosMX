"""
booking_engine.py
Implements the "Booking Engine functionalities" section of the roadmap:
  - actions the renter object needs to perform
  - actions the system (engine) has to perform
  - actions the owner object needs to perform
  - Feed functionality (for renter)

Storage is SQLite via SQLAlchemy (see db.py / models.py). The engine is
a thin service layer over the database session; feed scoring stays in
Python since the datasets are prototype-sized.

Unit of work: engine methods only modify the session (flushing so ids are
assigned and constraint errors surface at the call site) — they never
commit. The caller owns the transaction: for HTTP requests app.py commits
on success / rolls back on error at the request boundary, and the seed
commits once at the end.
"""

from __future__ import annotations
import datetime
import math
from typing import Optional

from sqlalchemy import func, select

import ledger
import events
import notifications
import payments
from db import db_session
from models import (
    new_id, PrivateBox, Stadium, User, OwnerProfile, Listing, BookingRecord,
    BoxRequest, RentRequest,
)


# Prototype geocoding: coordinates for the cities the app knows about.
# A real deployment would geocode the renter's address (or use device
# location) instead of a lookup table.
CITY_COORDS: dict[str, tuple[float, float]] = {
    "ciudad de méxico": (19.4326, -99.1332),
    "cdmx": (19.4326, -99.1332),
    "mexico city": (19.4326, -99.1332),
    "guadalajara": (20.6597, -103.3496),
    "monterrey": (25.6866, -100.3161),
    "puebla": (19.0414, -98.2063),
    "tijuana": (32.5149, -117.0382),
    "león": (21.1250, -101.6860),
    "leon": (21.1250, -101.6860),
}


UNVERIFIED_OWNER_MESSAGE = "Tu perfil está en revisión. Podrás publicar cuando lo aprobemos."
REJECTED_OWNER_MESSAGE = "Tu perfil de propietario fue rechazado. No puedes registrar ni publicar palcos."
SOCIAL_MEDIA_REQUIRED_MESSAGE = ("Vincula al menos una red social antes de solicitar un palco. "
                                 "Los propietarios la usan para conocer a quién le rentan.")


class StrandedPayment(ValueError):
    """A payment completed for a request that can no longer be booked (or a
    balance that was already collected). It has been refunded; the message
    tells the renter so."""
    def __init__(self, request):
        super().__init__("Este pago ya no correspondía a una reserva disponible; "
                         "te lo reembolsamos completo.")
        self.request = request


class MissingSocialMedia(ValueError):
    """The account must link a social account before it can request a suite.
    A ValueError subclass so existing error handling still turns it into a
    400; the API adds a flag so the frontend can offer to add one inline."""


RESPONSE_WINDOW = datetime.timedelta(days=3)
EVENT_DECISION_WINDOW = datetime.timedelta(days=7)


def compute_respond_by(date_str: str) -> str:
    """The owner must act by whichever comes first: 3 days after the
    request was sent, or 7 days before the event date."""
    event_cutoff = payments.event_start(date_str) - EVENT_DECISION_WINDOW
    request_cutoff = datetime.datetime.now(datetime.timezone.utc) + RESPONSE_WINDOW
    return min(request_cutoff, event_cutoff).isoformat()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers."""
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    a = (math.sin((rlat2 - rlat1) / 2) ** 2
         + math.cos(rlat1) * math.cos(rlat2) * math.sin((rlon2 - rlon1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


class BookingEngine:
    """Central engine tying together owners, renters, boxes, stadiums and
    rent requests, backed by the SQLAlchemy session."""

    # =======================================================================
    # Accounts (one kind of account for everyone)
    # =======================================================================

    def create_account(self, name: str, email: str, password: str,
                       location: str = "", social_media: Optional[dict] = None) -> User:
        user = User(name, email, password, location, social_media)
        db_session.add(user)
        db_session.flush()
        return user

    # =======================================================================
    # Owner capability / actions
    # =======================================================================

    def ensure_owner_profile(self, user_id: str) -> OwnerProfile:
        """Start owner onboarding for an account, or return the profile it
        already has. Safe to call repeatedly."""
        user = self._get_user(user_id)
        if user.owner_profile is None:
            user.owner_profile = OwnerProfile(status="draft")
            db_session.flush()
        return user.owner_profile

    def set_owner_status(self, user_id: str, status: str, notes: Optional[str] = None) -> OwnerProfile:
        """Manual review outcome (see scripts/approve_owner.py)."""
        profile = self.ensure_owner_profile(user_id)
        profile.set_status(status, notes)
        db_session.flush()
        return profile

    def create_private_box(self, owner_id: str, stadium_id: str, capacity: int,
                            location_in_stadium: str = "", description: str = "") -> PrivateBox:
        """Called once an owner provides box details; creates the instance,
        linked to the owner and to a stadium via its foreign keys. Any
        account with an owner profile that isn't rejected may create a
        suite; creating the first one moves a draft profile to pending
        (awaiting review) — publishing still needs a verified profile."""
        owner = self._get_user(owner_id)
        profile = owner.owner_profile
        if profile is None:
            raise ValueError("Primero activa tu perfil de propietario para registrar un palco.")
        if not profile.can_create_boxes:
            raise ValueError(REJECTED_OWNER_MESSAGE)
        if db_session.get(Stadium, stadium_id) is None:
            raise ValueError("Unknown stadium")

        box = PrivateBox(owner_id, stadium_id, capacity, location_in_stadium, description)
        db_session.add(box)
        if profile.status == "draft":
            profile.set_status("pending")
        db_session.flush()
        return box

    def add_listing(self, box_id: str, date: str, price: float,
                     capacity: Optional[int] = None, description: str = "",
                     is_private: bool = False) -> Listing:
        """Add Listing(): owner posts a date for which they want to rent
        their private box. Only verified owners can publish. A private
        listing never appears in available_boxes()/the renter feed — only
        by its own direct link, via get_listing()."""
        box = self._get_box(box_id)
        owner_profile = self._get_user(box.owner_id).owner_profile
        if owner_profile is not None and not owner_profile.can_create_boxes:
            raise ValueError(REJECTED_OWNER_MESSAGE)
        if owner_profile is None or not owner_profile.is_verified:
            raise ValueError(UNVERIFIED_OWNER_MESSAGE)
        if not description:
            stadium = self.get_stadium(box.stadium_id)
            description = events.event_on(stadium.name, date) if stadium else None
            description = description or ""
        self._require_upcoming(date)
        listing = box.add_listing(date, price, capacity, description, is_private)
        db_session.flush()
        return listing

    def remove_listing(self, box_id: str, date: str) -> bool:
        """Remove Listing(): remove a listing for a specific date; it
        disappears from the renters feed automatically since the feed is
        computed from available_dates."""
        box = self._get_box(box_id)
        removed = box.remove_listing(date)
        db_session.flush()
        return removed

    # =======================================================================
    # Renting (any account)
    # =======================================================================

    def save_preferences(self, renter_id: str, **prefs) -> User:
        renter = self._get_user(renter_id)
        renter.save_preferences(**prefs)
        db_session.flush()
        return renter

    def create_rent_request(self, renter_id: str, box_id: str, date: str,
                             message: str = "", event_type: str = "", company: str = "",
                             expected_guests: Optional[int] = None, max_guests: Optional[int] = None,
                             needs_catering: Optional[bool] = None) -> RentRequest:
        """Any account (owners included — they can rent any box but their
        own) selects a box+date to rent. Builds a request object with the
        renter's info and event details, and sends it to the booking engine
        (process_rent_request). Also records a BoxRequest directly on the
        box so the owner can see, for that specific date, who requested it
        and with what history — several renters can request the same date,
        so the box keeps all of them until one is accepted.

        Owners vet renters through their social accounts, so the account
        must have linked at least one before its first request (this used
        to be a signup requirement; it moved here so signup stays simple)."""
        self._require_upcoming(date)
        renter = self._get_user(renter_id)
        box = self._get_box(box_id)
        if box.owner_id == renter_id:
            raise ValueError("Este palco es tuyo — solo puedes rentar palcos de otros propietarios.")
        if not renter.has_social_media:
            raise MissingSocialMedia(SOCIAL_MEDIA_REQUIRED_MESSAGE)
        listing = box.find_listing(date)
        if listing is None:
            raise ValueError("No listing available for that date")
        if max_guests is not None and expected_guests is not None and max_guests < expected_guests:
            raise ValueError("El máximo de invitados no puede ser menor al número esperado.")
        capacity = listing.capacity or box.capacity
        for label, guests in (("esperado", expected_guests), ("máximo", max_guests)):
            if guests is not None and guests > capacity:
                raise ValueError(f"El número {label} de invitados ({guests}) supera la capacidad "
                                 f"del palco ({capacity} personas).")

        # Snapshot the renter's track record BEFORE adding this request.
        history_summary = self._renter_history_summary(renter)

        request = RentRequest(
            box_id=box_id,
            listing_id=listing.listing_id,
            renter_id=renter_id,
            date=date,
            price=listing.price,
            message=message,
            event_type=event_type,
            company=company,
            expected_guests=expected_guests,
            max_guests=max_guests,
            needs_catering=needs_catering,
            respond_by=compute_respond_by(date),
            renter_snapshot={
                "email": renter.email,
                "renting_history_count": len(history_summary),
                "social_media": renter.social_media,
                "location": renter.location,
            },
        )
        db_session.add(request)
        db_session.flush()  # assigns request.id before we mirror it on the box

        box.add_request(BoxRequest(
            request_id=request.id,
            renter_id=renter.id,
            renter_name=renter.name,
            date=date,
            message=message,
            event_type=event_type,
            company=company,
            expected_guests=expected_guests,
            max_guests=max_guests,
            needs_catering=needs_catering,
            renter_history=history_summary,
        ))
        db_session.flush()
        # Tell the owner now rather than on the daily runner; the runner
        # still picks up anything that slipped (owner_notified_at IS NULL).
        notifications.send_new_request_email(self._get_user(box.owner_id), box, request)
        request.owner_notified_at = payments.now().isoformat()
        return self.process_rent_request(request)

    def _renter_history_summary(self, renter: User) -> list[dict]:
        """Summarized past requests for a renter (their own booking record,
        not the box's) — embedded onto each BoxRequest so an owner can
        gauge a renter's track record without a separate lookup."""
        past_requests = db_session.scalars(
            select(RentRequest).where(RentRequest.renter_id == renter.id))
        return [{
            "request_id": past.id,
            "box_id": past.box_id,
            "date": past.date,
            "price": past.price,
            "status": past.status,
        } for past in past_requests]

    # =======================================================================
    # Paying (PalcosMX holds the money: see payments.py for the rules)
    # =======================================================================

    def submit_payment(self, request_id: str, provider: str, token: str,
                        amount: float, deposit: float) -> RentRequest:
        """Legacy simulated, self-reported payment. Only while Stripe isn't
        configured; it just runs the (simulated) checkout."""
        if payments.is_configured():
            raise ValueError("El pago se realiza con tarjeta a través de Stripe.")
        _, request = self.start_checkout(request_id)
        return request

    def payment_plan(self, request: RentRequest) -> dict:
        return payments.plan_for(request.price, request.date)

    def cancellation_preview(self, request: RentRequest, cancelled_by: str = "renter") -> Optional[dict]:
        """What a cancellation now would refund; None when there is nothing
        to cancel."""
        if request.status not in ("accepted", "reserved", "paid"):
            return None
        pay = request.payment or {}
        return payments.refund_for(request.price, pay.get("paid_total", 0.0),
                                   pay.get("reservation_fee", 0.0), request.date, cancelled_by)

    def start_checkout(self, request_id: str) -> tuple[Optional[str], RentRequest]:
        """Begin a payment: the first one for an accepted request (the full
        price, or the reservation fee when the event is far out) or the
        outstanding balance of a reserved one. Returns the Stripe Checkout
        URL to send the renter to. Without Stripe configured the charge is
        simulated right away and the URL is None."""
        request = self._get_request(request_id)
        if request.status in ("paid", "completed"):
            return None, request
        if payments.now() >= payments.event_start(request.date):
            raise ValueError("Este evento ya pasó; ya no se puede pagar.")
        pay = dict(request.payment or {})

        if request.status == "accepted":
            plan = self.payment_plan(request)
            kind = plan["mode"]  # "reservation" | "full"
            amount = plan["charge_now"]
            label = "Anticipo de reservación" if kind == "reservation" else "Pago total"
            pay.update({
                "provider": "stripe",
                "currency": payments.CURRENCY,
                "price": request.price,
                "reservation_fee": plan["reservation_fee"],
                "balance": plan["balance"],
                "balance_due_at": plan["balance_due_at"],
                "balance_deadline": plan["balance_deadline"],
                "balance_status": "scheduled" if kind == "reservation" else "not_applicable",
                "deposit": {"amount": plan["deposit"], "status": "pending", "intent_id": None},
                "charges": [],
                "refunds": [],
                "paid_total": 0.0,
                "platform_fee": payments.money(request.price * payments.PLATFORM_FEE_RATE),
                "owner_share": payments.money(request.price * (1 - payments.PLATFORM_FEE_RATE)),
                "payout_status": "held",  # escrow: released to the owner after the event (Connect, later)
            })
        elif request.status == "reserved" and pay.get("balance_status") in ("scheduled", "action_required"):
            kind, amount, label = "balance", pay["balance"], "Saldo de la reservación"
        else:
            raise ValueError("Request must be accepted before payment can be submitted")

        renter = self._get_user(request.renter_id)
        box = self._get_box(request.box_id)
        stadium = self.get_stadium(box.stadium_id)
        started = payments.start_checkout(request, renter, box, stadium.name if stadium else "",
                                          amount, label)
        pay.update({
            "customer_id": started["customer_id"],
            "checkout_session_id": started["checkout_session_id"],
            "checkout_kind": kind,
            "checkout_amount": amount,
        })
        request.payment = pay  # reassign: JSON column
        db_session.flush()
        if started["url"] is None:  # simulated
            return None, self.confirm_checkout(request_id, started["checkout_session_id"])
        return started["url"], request

    def confirm_checkout(self, request_id: str, checkout_session_id: str) -> RentRequest:
        """The renter is back from Stripe (or the webhook fired): verify the
        session, record the charge and move the booking along. Safe to call
        more than once."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        payable = request.status in ("accepted", "reserved")
        if request.status in ("paid", "completed") and pay.get("checkout_session_id") != checkout_session_id:
            return request
        if not payable and pay.get("checkout_session_id") != checkout_session_id:
            raise ValueError("Request must be accepted before payment can be submitted")
        if pay.get("checkout_session_id") != checkout_session_id:
            if pay.get("checkout_session_id") is None:
                return request  # already confirmed by the other path
            raise payments.PaymentError("La sesión de pago no corresponde a esta solicitud.")

        details = payments.confirm_checkout(checkout_session_id, request)
        if details is None:
            if not payable:
                raise ValueError("Request must be accepted before payment can be submitted")
            raise payments.PaymentError("El pago aún no se ha completado.")
        kind = pay.pop("checkout_kind")
        amount = details["amount"] if details["amount"] is not None else pay.get("checkout_amount")
        pay.pop("checkout_session_id", None)
        pay.pop("checkout_amount", None)
        pay["payment_method_id"] = details["payment_method_id"]
        if details.get("customer_id"):
            pay["customer_id"] = details["customer_id"]

        # Money that can't buy anything goes straight back: the request was
        # rejected or cancelled while the renter was on Stripe's page, or the
        # balance was already collected by the runner in the meantime.
        balance_already_paid = kind == "balance" and pay.get("balance_status") == "paid"
        if not payable or balance_already_paid:
            self._refund_stranded(request, pay, kind, details["intent_id"], amount,
                                  "request_not_payable" if not payable else "balance_already_paid")
            raise StrandedPayment(request)

        self._record_charge(pay, kind, details["intent_id"], amount)
        ledger.record(request, kind, amount, details["intent_id"])
        request.payment = pay
        db_session.flush()

        if kind == "reservation":
            self._lock_booking(request, "reserved")
            renter = self._get_user(request.renter_id)
            notifications.send_reservation_paid_email(renter, self._get_box(request.box_id), request)
        else:
            if kind == "balance":
                pay = dict(request.payment); pay["balance_status"] = "paid"; request.payment = pay
            self._settle(request)
        db_session.flush()
        return request

    def expire_acceptance(self, request_id: str) -> RentRequest:
        """Runner: the renter didn't pay in time. The request goes back to
        rejected so the owner can accept another candidate."""
        request = self._get_request(request_id)
        if request.status != "accepted":
            return request
        self.reject_booking(request.id, reason="No se completó el pago dentro del plazo.")
        notifications.send_acceptance_expired_email(
            self._get_user(request.renter_id), self._get_box(request.box_id), request)
        return request

    def collect_balance(self, request_id: str) -> RentRequest:
        """Runner: charge the outstanding balance to the saved card once the
        event is within the reservation window. On a decline the renter is
        asked to pay it through Checkout before the deadline."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        if request.status != "reserved" or pay.get("balance_status") not in ("scheduled", "action_required"):
            return request
        renter = self._get_user(request.renter_id)
        box = self._get_box(request.box_id)
        if pay.get("checkout_kind") == "balance" and pay.get("checkout_session_id"):
            # The renter may be paying the balance by card right now. Close
            # that session before charging; if it already completed, that
            # payment is the balance and no off-session charge is needed.
            outcome = payments.expire_checkout(pay["checkout_session_id"])
            if outcome == "complete":
                return self.confirm_checkout(request.id, pay["checkout_session_id"])
            if outcome != "expired":
                return request  # unsure: try again on the next pass rather than risk a double charge
            for key in ("checkout_session_id", "checkout_kind", "checkout_amount"):
                pay.pop(key, None)
            request.payment = pay
            db_session.flush()
        result = payments.charge_saved_card(
            pay["customer_id"], pay.get("payment_method_id"), pay["balance"],
            f"Saldo de la reservación · solicitud {request.id}", request.id, "balance")
        if result["status"] == "succeeded":
            self._record_charge(pay, "balance", result["intent_id"], pay["balance"])
            ledger.record(request, "balance", pay["balance"], result["intent_id"])
            pay["balance_status"] = "paid"
            request.payment = pay
            db_session.flush()
            self._settle(request)
            notifications.send_balance_charged_email(renter, box, request)
        else:
            ledger.record(request, "balance", pay["balance"], result["intent_id"],
                          status=result["status"])
            already_asked = pay.get("balance_status") == "action_required"
            pay["balance_status"] = "action_required"
            pay["balance_failure"] = result["status"]
            request.payment = pay
            db_session.flush()
            if not already_asked:
                notifications.send_balance_failed_email(renter, box, request)
        return request

    def cancel_booking(self, request_id: str, cancelled_by: str, reason: str = "") -> RentRequest:
        """Cancel an accepted/reserved/paid booking and refund per policy
        (payments.refund_for). `cancelled_by` is 'renter', 'owner' or
        'system' (unpaid balance: treated like a renter cancellation)."""
        request = self._get_request(request_id)
        if request.status not in ("accepted", "reserved", "paid"):
            raise ValueError("Esta solicitud ya no se puede cancelar.")
        self._close_open_checkout(request)
        pay = dict(request.payment or {})
        box = self._get_box(request.box_id)
        renter = self._get_user(request.renter_id)

        outcome = payments.refund_for(request.price, pay.get("paid_total", 0.0),
                                      pay.get("reservation_fee", 0.0), request.date,
                                      "owner" if cancelled_by == "owner" else "renter")
        # The policy keeps a share of the price. If less than that was paid
        # (the balance never arrived), charge the difference to the saved
        # card so an unpaid balance is never cheaper than cancelling.
        penalty = outcome["penalty_due"]
        if penalty > 0 and cancelled_by != "owner":
            charged = payments.charge_saved_card(
                pay.get("customer_id"), pay.get("payment_method_id"), penalty,
                f"Cargo por cancelación · solicitud {request.id}", request.id, "penalty")
            ledger.record(request, "penalty", penalty, charged["intent_id"], status=charged["status"])
            if charged["status"] == "succeeded":
                self._record_charge(pay, "penalty", charged["intent_id"], penalty)
                outcome = {**outcome, "kept": payments.money(outcome["kept"] + penalty), "penalty_due": 0.0}
            else:
                pay["penalty_owed"] = penalty
                pay["penalty_failure"] = charged["status"]

        # Refund the most recent charges first until the amount is covered.
        to_refund = outcome["refund"]
        refunds = list(pay.get("refunds", []))
        for charge in reversed(pay.get("charges", [])):
            if to_refund <= 0:
                break
            if charge["kind"] == "penalty":
                continue
            part = min(to_refund, charge["amount"])
            done = payments.refund(charge["intent_id"], part, request.id, f"cancelled_by_{cancelled_by}")
            refunds.append({**done, "charge_intent_id": charge["intent_id"], "kind": charge["kind"],
                            "at": payments.now().isoformat()})
            ledger.record(request, "refund", done["amount"], done["refund_id"])
            to_refund = payments.money(to_refund - part)
        deposit = dict(pay.get("deposit") or {})
        if deposit.get("status") == "authorized":
            payments.release_deposit(deposit.get("intent_id"))
            deposit["status"] = "released"
            ledger.record(request, "deposit_release", deposit["amount"], deposit["intent_id"])
        pay.update({
            "refunds": refunds,
            "refunded_total": payments.money(sum(r["amount"] for r in refunds)),
            "kept_total": outcome["kept"],
            "deposit": deposit,
            "balance_status": "cancelled" if pay.get("balance_status") in ("scheduled", "action_required") else pay.get("balance_status"),
            "payout_status": "n/a",
            "cancellation": {"by": cancelled_by, "rule": outcome["rule"], "reason": reason,
                             "at": payments.now().isoformat()},
        })
        request.payment = pay
        request.status = "cancelled"
        request.reject_reason = reason or outcome["text"]
        box.set_request_status(request.id, "cancelled", request.reject_reason)
        self._unlock_booking(request, box)
        db_session.flush()

        owner = self._get_user(box.owner_id)
        notifications.send_booking_cancelled_email(renter, owner, box, request, outcome, cancelled_by)
        return request

    def claim_deposit(self, request_id: str, amount: float, reason: str,
                      evidence: Optional[list] = None) -> RentRequest:
        """Owner keeps part (or all) of the deposit for damages. Allowed
        from the event date until the runner releases the hold. The claim
        needs a reason and evidence (photo links or a description); the
        hold is captured right away because it expires, and the renter
        gets CLAIM_RESPONSE_HOURS to answer, which flags the claim for a
        manual review (see respond_to_deposit_claim)."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        deposit = dict(pay.get("deposit") or {})
        if request.status not in ("paid", "completed") or deposit.get("status") != "authorized":
            raise ValueError("No hay un depósito retenido para esta reserva.")
        if payments.now() < payments.event_start(request.date):
            raise ValueError("El depósito solo se puede reclamar después del evento.")
        if not reason.strip():
            raise ValueError("Describe el motivo de la reclamación.")
        evidence = [str(e).strip() for e in (evidence or []) if str(e).strip()]
        if not evidence:
            raise ValueError("Adjunta evidencia: enlaces a fotos o una descripción de los daños.")
        amount = payments.money(amount)
        if amount <= 0 or amount > deposit["amount"]:
            raise ValueError(f"El monto debe estar entre $1 y ${deposit['amount']:,.2f} MXN.")
        captured = payments.capture_deposit(deposit["intent_id"], amount)
        ledger.record(request, "deposit_capture", captured, deposit["intent_id"], note=reason.strip())
        now = payments.now()
        deposit.update({
            "status": "captured", "captured_amount": captured,
            "claim_reason": reason.strip(), "claim_evidence": evidence,
            "claimed_at": now.isoformat(),
            "respond_by": (now + datetime.timedelta(hours=payments.CLAIM_RESPONSE_HOURS)).isoformat(),
            "claim_status": "open",
        })
        pay["deposit"] = deposit
        request.payment = pay
        db_session.flush()
        notifications.send_deposit_claimed_email(self._get_user(request.renter_id),
                                                 self._get_box(request.box_id), request, captured, reason)
        return request

    def respond_to_deposit_claim(self, request_id: str, message: str) -> RentRequest:
        """The renter disagrees with a deposit claim. Recorded on the booking
        and sent to the owner and the platform for a manual decision; any
        refund of the captured amount is done by hand in Stripe."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        deposit = dict(pay.get("deposit") or {})
        if deposit.get("status") != "captured" or deposit.get("claim_status") != "open":
            raise ValueError("No hay una reclamación abierta sobre este depósito.")
        if payments.now() > datetime.datetime.fromisoformat(deposit["respond_by"]):
            raise ValueError("El plazo para responder a la reclamación ya venció.")
        if not message.strip():
            raise ValueError("Escribe tu respuesta.")
        deposit.update({"claim_status": "disputed", "renter_response": message.strip(),
                        "responded_at": payments.now().isoformat()})
        pay["deposit"] = deposit
        request.payment = pay
        db_session.flush()
        box = self._get_box(request.box_id)
        notifications.send_deposit_claim_disputed_email(
            self._get_user(box.owner_id), self._get_user(request.renter_id), box, request, message)
        return request

    def record_dispute(self, event: dict) -> Optional[RentRequest]:
        """Stripe says a cardholder disputed a charge. Find the booking by
        the charge's PaymentIntent, record it and alert the platform; the
        booking itself is left alone for a human to decide."""
        obj = event["data"]["object"]
        intent_id = obj["payment_intent"] if "payment_intent" in obj else None
        if not intent_id:
            return None
        request = self._find_request_by_intent(intent_id)
        if request is None:
            print(f"[palcos] Dispute {obj['id']} on unknown payment {intent_id}")
            return None
        pay = dict(request.payment or {})
        disputes = list(pay.get("disputes", []))
        entry = {
            "id": obj["id"], "intent_id": intent_id, "amount": obj["amount"] / 100,
            "reason": obj["reason"] if "reason" in obj else None,
            "status": obj["status"] if "status" in obj else None,
            "event": event["type"], "at": payments.now().isoformat(),
        }
        disputes = [d for d in disputes if d["id"] != entry["id"]] + [entry]
        pay["disputes"] = disputes
        existing = ledger._find(entry["id"], kind="dispute")
        if existing is None:
            ledger.record(request, "dispute", entry["amount"], entry["id"],
                          status=entry["status"] or event["type"], note=entry.get("reason") or "")
        else:
            existing.status = entry["status"] or event["type"]
        pay["payout_status"] = "frozen" if event["type"] != "charge.dispute.closed" else pay.get("payout_status")
        request.payment = pay
        db_session.flush()
        if event["type"] == "charge.dispute.created":
            notifications.send_dispute_alert_email(request, entry)
        return request

    def _find_request_by_intent(self, intent_id: str) -> Optional[RentRequest]:
        for r in db_session.scalars(select(RentRequest).where(RentRequest.payment.is_not(None))):
            pay = r.payment or {}
            if any(c.get("intent_id") == intent_id for c in pay.get("charges", [])):
                return r
            if (pay.get("deposit") or {}).get("intent_id") == intent_id:
                return r
        return None

    def release_deposit(self, request_id: str) -> RentRequest:
        """Runner (or a manual call): give the deposit back after the event."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        deposit = dict(pay.get("deposit") or {})
        if deposit.get("status") == "authorized":
            payments.release_deposit(deposit.get("intent_id"))
            deposit["status"] = "released"
            deposit["released_at"] = payments.now().isoformat()
            ledger.record(request, "deposit_release", deposit["amount"], deposit["intent_id"])
            pay["deposit"] = deposit
            request.payment = pay
            db_session.flush()
        return request

    # -- internals ---------------------------------------------------------

    def _close_open_checkout(self, request: RentRequest) -> None:
        """Expire a Checkout Session the renter may still have open. If it
        turns out they already paid, leave the session recorded so the
        confirmation path refunds it (see confirm_checkout)."""
        pay = dict(request.payment or {})
        session_id = pay.get("checkout_session_id")
        if not session_id:
            return
        if payments.expire_checkout(session_id) == "complete":
            return
        for key in ("checkout_session_id", "checkout_kind", "checkout_amount"):
            pay.pop(key, None)
        request.payment = pay

    def _refund_stranded(self, request: RentRequest, pay: dict, kind: str,
                         intent_id: str, amount: float, reason: str) -> None:
        done = payments.refund(intent_id, amount, request.id, reason)
        ledger.record(request, "checkout", amount, intent_id, note=f"stranded: {reason}")
        ledger.record(request, "refund", done["amount"], done["refund_id"], note=f"stranded: {reason}")
        refunds = list(pay.get("refunds", []))
        refunds.append({**done, "charge_intent_id": intent_id, "kind": f"stranded_{kind}",
                        "reason": reason, "at": payments.now().isoformat()})
        pay["refunds"] = refunds
        pay["refunded_total"] = payments.money(sum(r["amount"] for r in refunds))
        request.payment = pay
        db_session.flush()
        notifications.send_stranded_payment_refunded_email(
            self._get_user(request.renter_id), self._get_box(request.box_id), request, amount, reason)

    @staticmethod
    def _require_upcoming(date: str) -> None:
        if date < payments.today():
            raise ValueError("Esta fecha ya pasó.")

    @staticmethod
    def _record_charge(pay: dict, kind: str, intent_id: str, amount: float) -> None:
        charges = list(pay.get("charges", []))
        charges.append({"kind": kind, "intent_id": intent_id, "amount": payments.money(amount),
                        "at": payments.now().isoformat()})
        pay["charges"] = charges
        pay["paid_total"] = payments.money(sum(c["amount"] for c in charges))

    def _settle(self, request: RentRequest) -> None:
        """The price is fully paid: mark paid. The deposit is held two days
        before the event (runner.hold_deposits), or right now if the event
        is already that close, so the hold outlives the event."""
        pay = dict(request.payment or {})
        deposit = dict(pay.get("deposit") or {})
        if deposit.get("status") == "pending":
            deposit["hold_due_at"] = payments.deposit_hold_due(request.date).isoformat()
            pay["deposit"] = deposit
        pay["paid_at"] = payments.now().isoformat()
        request.payment = pay
        self._lock_booking(request, "paid")
        if payments.now() >= payments.deposit_hold_due(request.date):
            self.hold_deposit(request.id)

    def hold_deposit(self, request_id: str) -> RentRequest:
        """Place the deposit hold on the saved card. Retried by the runner on
        every pass until it succeeds or the event starts."""
        request = self._get_request(request_id)
        pay = dict(request.payment or {})
        deposit = dict(pay.get("deposit") or {})
        if request.status not in ("paid", "completed") or deposit.get("status") != "pending":
            return request
        held = payments.hold_deposit(pay.get("customer_id"), pay.get("payment_method_id"),
                                     deposit.get("amount", 0.0), request.id)
        if held["status"] != "not_required":
            ledger.record(request, "deposit_hold", deposit.get("amount", 0.0), held["intent_id"],
                          status=held["status"])
        if held["status"] in ("authorized", "not_required"):
            deposit.update({"intent_id": held["intent_id"], "status": held["status"],
                            "held_at": payments.now().isoformat()})
        else:
            deposit["last_failure"] = held["status"]
            deposit["last_attempt_at"] = payments.now().isoformat()
        pay["deposit"] = deposit
        request.payment = pay
        db_session.flush()
        return request

    def _lock_booking(self, request: RentRequest, status: str) -> None:
        """The date is taken: record the booking on the box (which removes
        the listing), reject every competing request, set the status. This
        is the point competing requests lose, not accept_booking (see
        there for why)."""
        request.status = status
        box = self._get_box(request.box_id)
        box.set_request_status(request.id, status)
        pay = dict(request.payment or {})
        if not pay.get("locked"):
            renter = self._get_user(request.renter_id)
            box.record_booking(BookingRecord(
                date=request.date,
                price_rented=request.price,
                price_owner_received=pay.get("owner_share", payments.money(request.price * (1 - payments.PLATFORM_FEE_RATE))),
                renter_name=renter.name,
                stadium_id=box.stadium_id,
                location_in_stadium=box.location_in_stadium,
                event_description=request.renter_snapshot.get("event_description", ""),
            ))
            others = db_session.scalars(
                select(RentRequest).where(
                    RentRequest.id != request.id,
                    RentRequest.box_id == request.box_id,
                    RentRequest.date == request.date,
                    RentRequest.status.in_(["pending", "accepted"]),
                ))
            for other in others:
                self.reject_booking(other.id, reason="El palco ya fue confirmado con otro arrendatario para esta fecha.")
            pay["locked"] = True
            request.payment = pay
        db_session.flush()

    def _unlock_booking(self, request: RentRequest, box: PrivateBox) -> None:
        """A cancelled booking frees the date's booking record. The listing
        itself is not restored: the owner decides whether to publish again."""
        for record in list(box.booking_history):
            if record.date == request.date and record.renter_name == self._get_user(request.renter_id).name:
                box.booking_history.remove(record)
                db_session.delete(record)
                break

    def get_instructions(self, request_id: str) -> str:
        """Get instructions(): once approved & paid, send instructions on
        what to expect and how to access the box."""
        request = self._get_request(request_id)
        if request.status != "paid":
            raise ValueError("Payment must be completed before instructions are released")
        box = self._get_box(request.box_id)
        stadium = self.get_stadium(box.stadium_id)
        stadium_name = stadium.name if stadium else "the venue"
        instructions = (
            f"Your suite at {stadium_name} is confirmed for {request.date}. "
            f"Box location: {box.location_in_stadium or 'see venue map on arrival'}. "
            f"Show your confirmation code {request.id} at the private entrance. "
            f"Capacity: {box.capacity} guests."
        )
        request.instructions = instructions
        request.status = "completed"
        db_session.flush()
        return instructions

    def post_visit_survey(self, request_id: str, box_experience: int,
                           booking_experience: int, comments: str = "") -> dict:
        """Post visit survey(): collect feedback after the reservation."""
        request = self._get_request(request_id)
        survey = {
            "box_experience": box_experience,       # e.g. 1-5
            "booking_experience": booking_experience,
            "comments": comments,
        }
        request.survey = survey
        db_session.flush()
        return survey

    # =======================================================================
    # System / engine actions
    # =======================================================================

    def process_rent_request(self, request: RentRequest) -> RentRequest:
        """Listener that receives booking requests and routes them to the
        owner. If multiple requests come in for the same box/date, they are
        all surfaced to the owner (solves the race-condition problem) and
        the owner picks which to accept. The request stays 'pending'; the
        owner sees it via /solicitudes and gets emailed by runner.py."""
        return request

    def list_requests_for_renter(self, renter_id: str) -> list[RentRequest]:
        stmt = select(RentRequest).where(RentRequest.renter_id == renter_id)
        return list(db_session.scalars(stmt))

    def accept_booking(self, request_id: str) -> RentRequest:
        """Owner accepts one of possibly several pending requests for the
        same box/date. Marks it 'accepted' and emails the renter (next
        step: payment) — but does NOT reject the other pending requests
        yet: they stay available as backups in case this one doesn't pay
        in time, letting the owner accept a secondary request instead. All
        pending requests are only auto-rejected once one of them actually
        gets paid (see process_payment).

        If a DIFFERENT request for the same box/date is still 'accepted'
        (the owner is now accepting a secondary candidate because the
        first never paid), that stale acceptance is superseded/rejected
        now — only one request can be 'accepted' at a time per box/date,
        since only one can go on to actually pay."""
        request = self._get_request(request_id)
        self._require_upcoming(request.date)
        box = self._get_box(request.box_id)
        request.status = "accepted"
        box.set_request_status(request_id, "accepted")
        # The renter must pay within a window or the acceptance expires
        # (runner.expire_unpaid_acceptances); it keeps the date from being
        # held for free and lets the owner accept someone else.
        request.payment = {**(request.payment or {}),
                           "pay_by": payments.pay_by(request.date).isoformat(),
                           "pay_reminder_sent_at": None}

        renter = self._get_user(request.renter_id)
        notifications.send_request_accepted_email(renter, box, request)

        stale_accepted = db_session.scalars(
            select(RentRequest).where(
                RentRequest.id != request.id,
                RentRequest.box_id == request.box_id,
                RentRequest.date == request.date,
                RentRequest.status == "accepted",
            ))
        for other in stale_accepted:
            self.reject_booking(other.id, reason="El propietario aceptó otra solicitud para este palco y fecha.")
        db_session.flush()
        return request

    def reject_booking(self, request_id: str, reason: str = "El propietario retiró su publicación.") -> RentRequest:
        """Owner declines a request (or it's auto-rejected as a side effect
        of another request being accepted for the same box/date). Renter
        is emailed with the reason."""
        request = self._get_request(request_id)
        box = self._get_box(request.box_id)
        request.status = "rejected"
        request.reject_reason = reason
        box.set_request_status(request_id, "rejected", reason)
        self._close_open_checkout(request)
        db_session.flush()

        renter = self._get_user(request.renter_id)
        notifications.send_request_rejected_email(renter, box, request)
        return request

    def available_boxes(self, stadium_id: Optional[str] = None) -> list[dict]:
        """Available boxes(): queries all boxes to see which upcoming dates
        are available, sorted by date then stadium, for use in the renter feed.
        Never includes a private (invite-only) listing — those are only
        reachable by their own direct link, via get_listing()."""
        stmt = (select(Listing, PrivateBox)
                .join(PrivateBox, Listing.box_id == PrivateBox.id)
                .where(Listing.date >= payments.today())
                .where(Listing.is_private.is_(False))
                .order_by(Listing.date, PrivateBox.stadium_id))
        if stadium_id:
            stmt = stmt.where(PrivateBox.stadium_id == stadium_id)
        return [{"box": box, "listing": listing}
                for listing, box in db_session.execute(stmt)]

    def get_listing(self, listing_id: str) -> Optional[dict]:
        """A single listing by id, private or not — the direct-link landing
        page (/palco/<listing_id>) is the only other way to reach a private
        one, so this intentionally bypasses the is_private filter above."""
        row = db_session.execute(
            select(Listing, PrivateBox)
            .join(PrivateBox, Listing.box_id == PrivateBox.id)
            .where(Listing.listing_id == listing_id)
        ).first()
        return {"box": row[1], "listing": row[0]} if row else None

    # =======================================================================
    # Feed functionality (for renter)
    # =======================================================================

    def suggest_stadium(self, renter_id: str, price_tolerance: float = 0.2) -> list[dict]:
        """Suggest stadium(): show listings within +/-20% of the renter's
        price range that best align with preferred stadiums/teams/location.
        Uses a simple weighted-distance score (stand-in for a k-means-style
        multi-metric match: price proximity, location proximity, team match)."""
        renter = self._get_user(renter_id)
        prefs = renter.preferences or {}
        candidates = self.available_boxes()

        scored = []
        for entry in candidates:
            listing = entry["listing"]
            box = entry["box"]

            score = 0.0

            # Price proximity
            if prefs.get("price_max") is not None:
                lo = (prefs.get("price_min") or 0) * (1 - price_tolerance)
                hi = prefs["price_max"] * (1 + price_tolerance)
                if not (lo <= listing.price <= hi):
                    continue
                mid = ((prefs.get("price_min") or 0) + prefs["price_max"]) / 2 or 1
                score += 1 - min(abs(listing.price - mid) / mid, 1)

            # Preferred stadium match
            if prefs.get("preferred_stadiums"):
                score += 1.0 if box.stadium_id in prefs["preferred_stadiums"] else 0.0

            # Capacity bucket match
            if prefs.get("capacity_bucket"):
                score += 0.5 if self._capacity_in_bucket(box.capacity, prefs["capacity_bucket"]) else 0.0

            scored.append((score, entry))

        scored.sort(key=lambda t: t[0], reverse=True)
        return [entry for _, entry in scored]

    def filter_by_location(self, renter_id: str) -> list[dict]:
        """Filter by location(): boxes sorted by real geo distance (haversine)
        from the renter's city to the stadium, then by price within the same
        distance. Falls back to a city-name match when the renter's city
        isn't in the lookup table or the stadium has no coordinates."""
        renter = self._get_user(renter_id)
        candidates = self.available_boxes()
        renter_coords = CITY_COORDS.get((renter.location or "").strip().lower())

        def distance(entry) -> float:
            stadium = self.get_stadium(entry["box"].stadium_id)
            if not stadium or not renter.location:
                return 0.0
            if renter_coords and (stadium.latitude or stadium.longitude):
                return haversine_km(renter_coords[0], renter_coords[1],
                                    stadium.latitude, stadium.longitude)
            # Fallback: same city first, everything else after.
            return 0.0 if stadium.city.lower() == renter.location.lower() else 1e6

        candidates.sort(key=lambda e: (distance(e), e["listing"].price))
        return candidates

    def filter_by_stadium(self, stadium_id: str, sort_by: str = "price") -> list[dict]:
        """Filter by stadium(): all available boxes for a given stadium,
        rankable by capacity or price."""
        candidates = self.available_boxes(stadium_id=stadium_id)
        if sort_by == "capacity":
            candidates.sort(key=lambda e: e["box"].capacity, reverse=True)
        else:
            candidates.sort(key=lambda e: e["listing"].price)
        return candidates

    def box_ratings(self) -> dict[str, dict]:
        """Aggregate post-visit surveys into a per-box average rating.
        Returns {box_id: {"rating": 4.8, "review_count": 3}} for boxes that
        have at least one completed survey (box_experience, 1-5)."""
        rows = db_session.execute(
            select(RentRequest.box_id, RentRequest.survey)
            .where(RentRequest.survey.is_not(None)))
        scores: dict[str, list[float]] = {}
        for box_id, survey in rows:
            value = (survey or {}).get("box_experience")
            if isinstance(value, (int, float)):
                scores.setdefault(box_id, []).append(float(value))
        return {
            box_id: {"rating": round(sum(vals) / len(vals), 1), "review_count": len(vals)}
            for box_id, vals in scores.items()
        }

    def show_best_deals(self, top_n: int = 10) -> list[dict]:
        """Show best deals(): listings priced below their estimated fair
        value (fair value - listing price = discount)."""
        candidates = self.available_boxes()
        deals = []
        for entry in candidates:
            fair_value = self._estimate_fair_value(entry["box"])
            discount = fair_value - entry["listing"].price
            if discount > 0:
                deals.append({**entry, "fair_value": fair_value, "discount": discount})
        deals.sort(key=lambda e: e["discount"], reverse=True)
        return deals[:top_n]

    def _estimate_fair_value(self, box: PrivateBox) -> float:
        """Internal algorithm estimating fair value from capacity and
        stadium (placeholder linear model, calibrated to a luxury-suite
        price range of roughly $5k-$20k — replace with a trained model or
        real market comps in production)."""
        base = 3000 + box.capacity * 300
        stadium = self.get_stadium(box.stadium_id)
        premium = 1.05 if stadium else 1.0
        return round(base * premium, 2)

    @staticmethod
    def _capacity_in_bucket(capacity: int, bucket: str) -> bool:
        """Buckets are 'lo-hi' or 'lo+' (open ended)."""
        if bucket.endswith("+"):
            try:
                return capacity >= int(bucket[:-1])
            except ValueError:
                return False
        try:
            lo_str, hi_str = bucket.split("-")
            lo, hi = int(lo_str), int(hi_str)
            return lo <= capacity <= hi
        except (ValueError, AttributeError):
            return False

    # =======================================================================
    # Stadium management + lookups
    # =======================================================================

    def create_stadium(self, name: str, city: str, latitude: float = 0.0,
                        longitude: float = 0.0) -> Stadium:
        stadium = Stadium(name, city, latitude, longitude)
        db_session.add(stadium)
        db_session.flush()
        return stadium

    def refresh_demo_listings(self) -> int:
        """Demo palcos (is_seed_data) are there so the site is never empty.
        Once their dates pass they'd be hidden, so move any past demo
        listing forward in whole weeks until it is at least a week away.
        Real owners' listings are never touched. Returns how many moved."""
        today = payments.today()
        floor = (datetime.date.fromisoformat(today) + datetime.timedelta(days=7))
        moved = 0
        for box in db_session.scalars(select(PrivateBox).where(PrivateBox.is_seed_data.is_(True))):
            taken = {l.date for l in box.available_dates}
            for listing in box.available_dates:
                if listing.date >= today:
                    continue
                new_date = datetime.date.fromisoformat(listing.date)
                while new_date < floor or new_date.isoformat() in taken:
                    new_date += datetime.timedelta(days=7)
                taken.add(new_date.isoformat())
                listing.date = new_date.isoformat()
                moved += 1
        if moved:
            db_session.commit()
        return moved

    def list_stadiums(self) -> list[Stadium]:
        return list(db_session.scalars(select(Stadium)))

    def get_stadium(self, stadium_id: str) -> Optional[Stadium]:
        return db_session.get(Stadium, stadium_id)

    def get_user_by_email(self, email: str) -> Optional[User]:
        return db_session.scalar(select(User).where(func.lower(User.email) == email.lower()))

    def _get_user(self, user_id: str) -> User:
        user = db_session.get(User, user_id)
        if user is None:
            raise ValueError("Unknown user")
        return user

    def _get_box(self, box_id: str) -> PrivateBox:
        box = db_session.get(PrivateBox, box_id)
        if box is None:
            raise ValueError("Unknown private box")
        return box

    def _get_request(self, request_id: str) -> RentRequest:
        request = db_session.get(RentRequest, request_id)
        if request is None:
            raise ValueError("Unknown rent request")
        return request
