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

from sqlalchemy import select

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


class MissingSocialMedia(ValueError):
    """The account must link a social account before it can request a suite.
    A ValueError subclass so existing error handling still turns it into a
    400; the API adds a flag so the frontend can offer to add one inline."""


RESPONSE_WINDOW = datetime.timedelta(days=3)
EVENT_DECISION_WINDOW = datetime.timedelta(days=7)


def compute_respond_by(date_str: str) -> str:
    """The owner must act by whichever comes first: 3 days after the
    request was sent, or 7 days before the event date."""
    event_date = datetime.date.fromisoformat(date_str)
    event_cutoff = datetime.datetime.combine(
        event_date - EVENT_DECISION_WINDOW, datetime.time.min, tzinfo=datetime.timezone.utc)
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
                     capacity: Optional[int] = None, description: str = "") -> Listing:
        """Add Listing(): owner posts a date for which they want to rent
        their private box. Only verified owners can publish."""
        box = self._get_box(box_id)
        owner_profile = self._get_user(box.owner_id).owner_profile
        if owner_profile is not None and not owner_profile.can_create_boxes:
            raise ValueError(REJECTED_OWNER_MESSAGE)
        if owner_profile is None or not owner_profile.is_verified:
            raise ValueError(UNVERIFIED_OWNER_MESSAGE)
        listing = box.add_listing(date, price, capacity, description)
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

    def submit_payment(self, request_id: str, provider: str, token: str,
                        amount: float, deposit: float) -> RentRequest:
        """Submit payment(): the simulated, self-reported flow. Only allowed
        while Stripe isn't configured — with Stripe, use start_checkout /
        confirm_checkout so the booking is locked by a verified charge."""
        if payments.is_configured():
            raise ValueError("El pago se realiza con tarjeta a través de Stripe.")
        return self.process_payment(request_id, provider, token, amount, deposit)

    def start_checkout(self, request_id: str) -> tuple[Optional[str], RentRequest]:
        """Begin paying an accepted request. With Stripe configured, creates
        a Checkout Session and returns its URL for the renter to be sent to
        (the request stays 'accepted' until confirm_checkout). Without it,
        falls back to the simulated payment and returns (None, paid request)."""
        request = self._get_request(request_id)
        if request.status == "paid":
            return None, request
        if request.status != "accepted":
            raise ValueError("Request must be accepted before payment can be submitted")

        if not payments.is_configured():
            return None, self.process_payment(
                request_id, "simulated", "tok_demo", request.price,
                payments.deposit_for(request.price))

        renter = self._get_user(request.renter_id)
        box = self._get_box(request.box_id)
        stadium = self.get_stadium(box.stadium_id)
        started = payments.start_checkout(request, renter, box, stadium.name if stadium else "")
        # Reassign (JSON column): remember the session so confirm can check it.
        request.payment = {
            "provider": "stripe",
            "status": "checkout_pending",
            "checkout_session_id": started["checkout_session_id"],
            "customer_id": started["customer_id"],
        }
        db_session.flush()
        return started["url"], request

    def confirm_checkout(self, request_id: str, checkout_session_id: str) -> RentRequest:
        """Finish paying: verify the Checkout Session with Stripe, authorize
        the deposit hold and lock the booking (process_payment). Safe to
        call more than once — the renter's return and the webhook both do."""
        request = self._get_request(request_id)
        if request.status == "paid":
            return request
        if request.status != "accepted":
            raise ValueError("Request must be accepted before payment can be submitted")
        pending = (request.payment or {}).get("checkout_session_id")
        if pending and pending != checkout_session_id:
            raise payments.PaymentError("La sesión de pago no corresponde a esta solicitud.")

        details = payments.confirm_checkout(checkout_session_id, request)
        if details is None:
            raise payments.PaymentError("El pago aún no se ha completado.")
        return self.process_payment(request_id, details["provider"], details["token"],
                                    details["amount"], details["deposit"], details)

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
        box = self._get_box(request.box_id)
        request.status = "accepted"
        box.set_request_status(request_id, "accepted")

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
        db_session.flush()

        renter = self._get_user(request.renter_id)
        notifications.send_request_rejected_email(renter, box, request)
        return request

    def process_payment(self, request_id: str, provider: str, token: str,
                         amount: float, deposit: float,
                         details: Optional[dict] = None) -> RentRequest:
        """Record a completed payment: the rent is paid and the deposit
        (20% of the price with Stripe) is held as an authorization until the
        visit completes. `details` carries provider specifics (Stripe ids,
        deposit hold status) and is merged into the stored payment.

        This is the point the date is truly locked in, so it's also when
        every other request for the same box/date — pending or a stale
        'accepted' — gets auto-rejected (their renters notified), not at
        accept_booking time (see there for why)."""
        request = self._get_request(request_id)
        if request.status != "accepted":
            raise ValueError("Request must be accepted before payment can be submitted")
        if amount < request.price:
            raise ValueError("Payment is less than the listing price")
        if deposit < 0:
            raise ValueError("Deposit can't be negative")

        request.payment = {
            **(details or {}),
            "provider": provider,
            "token": token,
            "amount": amount,
            "deposit": deposit,
            "status": "in_escrow",
            "paid_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        request.status = "paid"

        # Record on the box + release owner's share (platform could take a cut here).
        box = self._get_box(request.box_id)
        renter = self._get_user(request.renter_id)
        owner_share = round(amount * 0.85, 2)  # example 15% platform fee
        box.record_booking(BookingRecord(
            date=request.date,
            price_rented=amount,
            price_owner_received=owner_share,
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

        db_session.flush()
        return request

    def available_boxes(self, stadium_id: Optional[str] = None) -> list[dict]:
        """Available boxes(): queries all boxes to see which dates are
        available, sorted by date then stadium, for use in the renter feed."""
        stmt = (select(Listing, PrivateBox)
                .join(PrivateBox, Listing.box_id == PrivateBox.id)
                .order_by(Listing.date, PrivateBox.stadium_id))
        if stadium_id:
            stmt = stmt.where(PrivateBox.stadium_id == stadium_id)
        return [{"box": box, "listing": listing}
                for listing, box in db_session.execute(stmt)]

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

    def list_stadiums(self) -> list[Stadium]:
        return list(db_session.scalars(select(Stadium)))

    def get_stadium(self, stadium_id: str) -> Optional[Stadium]:
        return db_session.get(Stadium, stadium_id)

    def get_user_by_email(self, email: str) -> Optional[User]:
        return db_session.scalar(select(User).where(User.email == email))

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
