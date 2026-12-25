"""
models.py
Core data classes for Palcos, matching the "Data Structure definitions"
section of the Technical Roadmap: PrivateBox, Stadium, and User
(one account for everyone, with an optional OwnerProfile), plus the
RentRequest lifecycle object.

Persisted to SQLite via SQLAlchemy (see db.py). Method names and
signatures are kept identical to the original in-memory prototype so
booking_engine.py and app.py stay stable.

Note on JSON columns (social_media, preferences, payment, survey, ...):
plain JSON columns are not change-tracked in place — always REASSIGN the
whole dict/list (e.g. `self.preferences = {**self.preferences, **prefs}`)
rather than mutating it, or the change silently won't persist.
"""

from __future__ import annotations
import uuid
import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (String, Integer, Float, Boolean, Text, JSON, ForeignKey, Numeric,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import generate_password_hash, check_password_hash

from db import Base


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def utcnow_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Private Box (+ Listing / BoxRequest / BookingRecord)
# ---------------------------------------------------------------------------

class Listing(Base):
    """One entry in a box's 'array of available dates'. A listing is for
    ONE box on ONE specific date, per the roadmap note.

    Carries its own stadium_id / location_in_stadium (copied from the
    parent PrivateBox at creation time) so a Listing is self-describing
    — useful once listings get passed around independently of their box
    (e.g. in the renter feed, or if a box's location ever changes later
    but past listings should keep the location they were booked at)."""
    __tablename__ = "listings"

    listing_id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    box_id: Mapped[str] = mapped_column(ForeignKey("boxes.id"))
    stadium_id: Mapped[str] = mapped_column(String(12))
    date: Mapped[str] = mapped_column(String)  # ISO date string, e.g. "2026-09-14"
    price: Mapped[float] = mapped_column(Float)
    capacity: Mapped[int] = mapped_column(Integer)
    location_in_stadium: Mapped[str] = mapped_column(String, default="")
    description: Mapped[str] = mapped_column(String, default="")
    # Invite-only: hidden from every renter feed (available_boxes() excludes
    # it), reachable only by its own direct link (/palco/<listing_id>) — for
    # an owner who already has a renter lined up and wants the platform's
    # payment/escrow/damage-deposit protection without public discovery.
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)

    box: Mapped["PrivateBox"] = relationship(back_populates="available_dates")

    def to_dict(self) -> dict:
        return {
            "listing_id": self.listing_id,
            "box_id": self.box_id,
            "stadium_id": self.stadium_id,
            "date": self.date,
            "price": self.price,
            "capacity": self.capacity,
            "location_in_stadium": self.location_in_stadium,
            "description": self.description,
            "is_private": self.is_private,
        }


class BoxRequest(Base):
    """One rent request submitted against a private box for a specific
    date. Kept directly on the PrivateBox (rather than only in the
    booking engine's request table) so an owner looking at a box can see
    who has asked for a date and with what context, without a separate
    lookup. Multiple renters can request the same date — the box keeps
    all of them until one is accepted (see PrivateBox.requested_dates)."""
    __tablename__ = "box_requests"

    request_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    box_id: Mapped[str] = mapped_column(ForeignKey("boxes.id"))
    renter_id: Mapped[str] = mapped_column(String(12))
    renter_name: Mapped[str] = mapped_column(String)
    date: Mapped[str] = mapped_column(String)
    message: Mapped[str] = mapped_column(String, default="")           # optional note from renter to owner
    event_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    company: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    expected_guests: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_guests: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    needs_catering: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    renter_history: Mapped[list] = mapped_column(JSON, default=list)   # summarized past bookings for this renter
    status: Mapped[str] = mapped_column(String, default="pending")     # pending | accepted | rejected
    reject_reason: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    requested_at: Mapped[str] = mapped_column(String, default=utcnow_iso)

    box: Mapped["PrivateBox"] = relationship(back_populates="box_requests")

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "box_id": self.box_id,
            "renter_id": self.renter_id,
            "renter_name": self.renter_name,
            "date": self.date,
            "message": self.message,
            "event_type": self.event_type,
            "company": self.company,
            "expected_guests": self.expected_guests,
            "max_guests": self.max_guests,
            "needs_catering": self.needs_catering,
            "renter_history": self.renter_history,
            "status": self.status,
            "reject_reason": self.reject_reason,
            "requested_at": self.requested_at,
        }


class BookingRecord(Base):
    """One entry in a box's booking history."""
    __tablename__ = "booking_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    box_id: Mapped[str] = mapped_column(ForeignKey("boxes.id"))
    stadium_id: Mapped[str] = mapped_column(String(12))
    date: Mapped[str] = mapped_column(String)
    price_rented: Mapped[float] = mapped_column(Float)
    price_owner_received: Mapped[float] = mapped_column(Float)
    renter_name: Mapped[str] = mapped_column(String)
    location_in_stadium: Mapped[str] = mapped_column(String, default="")
    event_description: Mapped[str] = mapped_column(String, default="")

    box: Mapped["PrivateBox"] = relationship(back_populates="booking_history")

    def to_dict(self) -> dict:
        return {
            "box_id": self.box_id,
            "stadium_id": self.stadium_id,
            "date": self.date,
            "price_rented": self.price_rented,
            "price_owner_received": self.price_owner_received,
            "renter_name": self.renter_name,
            "location_in_stadium": self.location_in_stadium,
            "event_description": self.event_description,
        }


class PrivateBox(Base):
    """Class object of a private box (see roadmap: Data Structure
    definitions -> Class object of a private box)."""
    __tablename__ = "boxes"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    stadium_id: Mapped[str] = mapped_column(ForeignKey("stadiums.id"))
    capacity: Mapped[int] = mapped_column(Integer)
    location_in_stadium: Mapped[str] = mapped_column(String, default="")  # e.g. "North East, 5th floor"
    description: Mapped[str] = mapped_column(String, default="")
    is_seed_data: Mapped[bool] = mapped_column(Boolean, default=False)  # True for demo boxes from seed()

    # array of available dates to be rented
    available_dates: Mapped[list[Listing]] = relationship(
        back_populates="box", cascade="all, delete-orphan", order_by=Listing.date)
    # requests against this box (see requested_dates property for the
    # roadmap's date -> [requests] dictionary view)
    box_requests: Mapped[list[BoxRequest]] = relationship(
        back_populates="box", cascade="all, delete-orphan", order_by=BoxRequest.requested_at)
    # dict/history of past bookings
    booking_history: Mapped[list[BookingRecord]] = relationship(
        back_populates="box", cascade="all, delete-orphan")

    def __init__(self, owner_id: str, stadium_id: str, capacity: int,
                 location_in_stadium: str = "", description: str = "", **kw):
        super().__init__(owner_id=owner_id, stadium_id=stadium_id, capacity=capacity,
                         location_in_stadium=location_in_stadium, description=description, **kw)

    # -- Add Listing() -----------------------------------------------------
    def add_listing(self, date: str, price: float, capacity: Optional[int] = None,
                     description: str = "", is_private: bool = False) -> Listing:
        """Owner publishes their private box to be rented for a specific
        date. Modifies 'array of available dates'."""
        listing = Listing(
            date=date,
            price=price,
            capacity=capacity if capacity is not None else self.capacity,
            stadium_id=self.stadium_id,
            location_in_stadium=self.location_in_stadium,
            description=description,
            is_private=is_private,
        )
        self.available_dates.append(listing)
        return listing

    # -- Remove Listing() ----------------------------------------------------
    def remove_listing(self, date: str) -> bool:
        """Owner removes a listing for a specific date. Automatically
        removes it from the renters' feed (it simply won't show up in
        available_boxes() anymore)."""
        before = len(self.available_dates)
        for l in [l for l in self.available_dates if l.date == date]:
            self.available_dates.remove(l)  # delete-orphan cascade deletes the row
        return len(self.available_dates) < before

    def find_listing(self, date: str) -> Optional[Listing]:
        for l in self.available_dates:
            if l.date == date:
                return l
        return None

    # -- request tracking (who has asked for which date) -------------------
    @property
    def requested_dates(self) -> dict[str, list[BoxRequest]]:
        """The roadmap's 'date -> requests for that date' dictionary,
        derived from the box_requests relationship."""
        out: dict[str, list[BoxRequest]] = {}
        for r in self.box_requests:
            out.setdefault(r.date, []).append(r)
        return out

    def add_request(self, box_request: BoxRequest) -> None:
        """Record a new rent request against this box. Several requests
        can pile up for the same date; all are kept until one is accepted."""
        self.box_requests.append(box_request)

    def get_requests(self, date: Optional[str] = None) -> list[BoxRequest]:
        """All requests for a specific date, or every request on this box
        if date is omitted."""
        if date is not None:
            return [r for r in self.box_requests if r.date == date]
        return list(self.box_requests)

    def find_request(self, request_id: str) -> Optional[BoxRequest]:
        for r in self.box_requests:
            if r.request_id == request_id:
                return r
        return None

    def set_request_status(self, request_id: str, status: str,
                            reason: Optional[str] = None) -> Optional[BoxRequest]:
        r = self.find_request(request_id)
        if r is not None:
            r.status = status
            if reason:
                r.reject_reason = reason
        return r

    def record_booking(self, record: BookingRecord) -> None:
        self.booking_history.append(record)
        # a completed booking is no longer available
        self.remove_listing(record.date)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "stadium_id": self.stadium_id,
            "capacity": self.capacity,
            "location_in_stadium": self.location_in_stadium,
            "description": self.description,
            "available_dates": [l.to_dict() for l in self.available_dates],
            "requested_dates": {
                date: [r.to_dict() for r in reqs] for date, reqs in self.requested_dates.items()
            },
            "booking_history": [b.to_dict() for b in self.booking_history],
        }


# ---------------------------------------------------------------------------
# Stadium
# ---------------------------------------------------------------------------

class Stadium(Base):
    """Class object of a stadium: a collection of private boxes."""
    __tablename__ = "stadiums"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String)
    city: Mapped[str] = mapped_column(String)
    latitude: Mapped[float] = mapped_column(Float, default=0.0)
    longitude: Mapped[float] = mapped_column(Float, default=0.0)
    is_seed_data: Mapped[bool] = mapped_column(Boolean, default=False)  # True for demo stadiums from seed()

    boxes: Mapped[list[PrivateBox]] = relationship()

    def __init__(self, name: str, city: str, latitude: float = 0.0, longitude: float = 0.0, **kw):
        super().__init__(name=name, city=city, latitude=latitude, longitude=longitude, **kw)

    @property
    def box_ids(self) -> list[str]:
        return [b.id for b in self.boxes]

    def add_box(self, box_id: str) -> None:
        # Membership is now derived from PrivateBox.stadium_id; kept as a
        # no-op for interface compatibility with the in-memory prototype.
        pass

    def get_boxes(self, all_boxes=None, sort_by: Optional[str] = None) -> list[PrivateBox]:
        """Return all boxes within the stadium. sort_by can be 'price',
        'capacity', or None. (all_boxes param kept for compatibility.)"""
        boxes = list(self.boxes)
        if sort_by == "capacity":
            boxes.sort(key=lambda b: b.capacity, reverse=True)
        elif sort_by == "price":
            def min_price(b: PrivateBox):
                prices = [l.price for l in b.available_dates]
                return min(prices) if prices else float("inf")
            boxes.sort(key=min_price)
        return boxes

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "city": self.city,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "box_ids": self.box_ids,
        }


# ---------------------------------------------------------------------------
# User — one account for everyone (single-account model)
# ---------------------------------------------------------------------------

DEFAULT_PREFERENCES = {
    "price_min": None,
    "price_max": None,
    "preferred_stadiums": [],   # list of stadium ids
    "preferred_teams": [],
    "capacity_bucket": None,    # e.g. "0-20", "20-50"
}

# Legacy value written to the required `role` column for every new account.
# Nothing reads it anymore; it stays so a rollback to the previous
# deployment (which still dispatches on it) keeps working. Removing the
# column is a follow-up task.
LEGACY_ROLE = "renter"


class User(Base):
    """One account for everyone: every user can browse, request and book
    suites. Owning suites is a capability added through `owner_profile`
    (see OwnerProfile), not a different kind of account.
    Passwords are hashed with werkzeug (pbkdf2)."""
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    role: Mapped[str] = mapped_column(String(10), default=LEGACY_ROLE)  # legacy, see LEGACY_ROLE
    name: Mapped[str] = mapped_column(String)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String)
    location: Mapped[str] = mapped_column(String, default="")
    social_media: Mapped[dict] = mapped_column(JSON, default=dict)  # e.g. {"instagram": "...", "linkedin": "..."}
    payment_method: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # 3rd party token, e.g. Stripe customer id
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmation_code: Mapped[Optional[str]] = mapped_column(String(6), nullable=True)  # simulated-email code
    preferences: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # renting preferences (feed)
    created_at: Mapped[str] = mapped_column(String, default=utcnow_iso)
    is_seed_data: Mapped[bool] = mapped_column(Boolean, default=False)  # True for demo accounts from seed()

    # Owner capability (None until the user starts owner onboarding).
    owner_profile: Mapped[Optional["OwnerProfile"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan")

    # Suites this account owns (ownership lives on PrivateBox.owner_id).
    boxes: Mapped[list[PrivateBox]] = relationship(
        primaryjoin="User.id == foreign(PrivateBox.owner_id)")

    # Requests this account has made as a renter.
    rent_requests: Mapped[list["RentRequest"]] = relationship(
        primaryjoin="User.id == foreign(RentRequest.renter_id)",
        order_by="RentRequest.created_at")

    def __init__(self, name: str, email: str, password: str,
                 location: str = "", social_media: Optional[dict] = None, **kw):
        kw.setdefault("preferences", dict(DEFAULT_PREFERENCES))
        kw.setdefault("role", LEGACY_ROLE)
        super().__init__(name=name, email=email,
                         password_hash=generate_password_hash(password),
                         location=location, social_media=social_media or {}, **kw)

    # -- account ------------------------------------------------------------
    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def confirm_account(self) -> None:
        """Screen 2: confirm account."""
        self.confirmed = True
        self.confirmation_code = None

    def connect_payment_method(self, provider: str, token: str) -> None:
        self.payment_method = {"provider": provider, "token": token}

    def connect_social_media(self, platform: str, handle: str) -> None:
        self.social_media = {**self.social_media, platform: handle}

    @property
    def has_social_media(self) -> bool:
        return any(v for v in (self.social_media or {}).values())

    # -- owner capability ---------------------------------------------------
    @property
    def is_owner(self) -> bool:
        return self.owner_profile is not None

    @property
    def is_verified_owner(self) -> bool:
        return self.owner_profile is not None and self.owner_profile.is_verified

    @property
    def box_ids(self) -> list[str]:
        return [b.id for b in self.boxes]  # one owner can own multiple boxes

    # -- renting ------------------------------------------------------------
    @property
    def booking_history_ids(self) -> list[str]:
        return [r.id for r in self.rent_requests]  # request ids

    def save_preferences(self, **prefs) -> None:
        # Reassign (don't mutate) so the JSON column change is persisted.
        self.preferences = {**(self.preferences or dict(DEFAULT_PREFERENCES)),
                            **{k: v for k, v in prefs.items() if v is not None}}

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "location": self.location,
            "social_media": self.social_media,
            "preferences": self.preferences,
            "confirmed": self.confirmed,
            "owner": self.owner_profile.to_dict() if self.owner_profile else None,
        }


OWNER_PROFILE_STATUSES = ("draft", "pending", "verified", "rejected")


class OwnerProfile(Base):
    """Owning suites is a capability added to a regular account, not a
    separate account type. The profile tracks where the user is in owner
    onboarding and whether we've vetted them:

    - draft:    onboarding started (profile created, no suite yet)
    - pending:  first suite created, awaiting manual review
    - verified: may publish listings
    - rejected: may not create suites or publish

    Approval/rejection is a manual command (scripts/approve_owner.py); the
    status is always read from the database, never cached in the session,
    so a decision takes effect on the user's very next request."""
    __tablename__ = "owner_profiles"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # proof of access / reviewer notes
    created_at: Mapped[str] = mapped_column(String, default=utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=utcnow_iso, onupdate=utcnow_iso)

    user: Mapped["User"] = relationship(back_populates="owner_profile")

    @property
    def is_verified(self) -> bool:
        return self.status == "verified"

    @property
    def can_create_boxes(self) -> bool:
        return self.status != "rejected"

    def set_status(self, status: str, notes: Optional[str] = None) -> None:
        if status not in OWNER_PROFILE_STATUSES:
            raise ValueError(f"Unknown owner profile status: {status}")
        self.status = status
        if notes is not None:
            self.verification_notes = notes

    def to_dict(self) -> dict:
        return {"status": self.status}


# ---------------------------------------------------------------------------
# Rent Request (booking-engine lifecycle object)
# ---------------------------------------------------------------------------

class RentRequest(Base):
    """Created by BookingEngine.create_rent_request(). Carries renter info
    so the owner has enough context to evaluate the request."""
    __tablename__ = "rent_requests"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    box_id: Mapped[str] = mapped_column(ForeignKey("boxes.id"))
    listing_id: Mapped[str] = mapped_column(String(12))
    renter_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    date: Mapped[str] = mapped_column(String)
    price: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | accepted | rejected | paid | completed
    reject_reason: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    message: Mapped[str] = mapped_column(String, default="")        # optional note from renter to owner
    # Event details collected on the request form, surfaced to the owner
    # both in the app (BoxRequest mirrors these) and in the notification
    # email (see notifications.send_new_request_email).
    event_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    company: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    expected_guests: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_guests: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    needs_catering: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    renter_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)  # history/email/social, etc.
    payment: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    survey: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=utcnow_iso)

    # Response-deadline tracking for the runner (see runner.py): the owner
    # must act by respond_by (3 days after created_at, or 7 days before the
    # event date if that's sooner). owner_notified_at / reminder_sent_at
    # track which emails the runner has already sent, so re-running it is
    # idempotent instead of re-sending.
    respond_by: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    owner_notified_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    reminder_sent_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class PaymentTransaction(Base):
    """One money movement, written by ledger.py and never changed afterwards
    (except an unapplied payment being applied). See ledger.py."""
    __tablename__ = "payment_transactions"
    __table_args__ = (UniqueConstraint("kind", "provider_id", name="uq_payment_kind_provider_id"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    rent_request_id: Mapped[str] = mapped_column(ForeignKey("rent_requests.id"), index=True)
    renter_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    box_id: Mapped[str] = mapped_column(ForeignKey("boxes.id"), index=True)
    # reservation | full | balance | checkout | refund | deposit_hold | deposit_capture | deposit_release
    kind: Mapped[str] = mapped_column(String(20))
    # succeeded | authorized | unapplied, or Stripe's failure code
    status: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    provider: Mapped[str] = mapped_column(String(20))  # stripe | simulated
    provider_id: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String, default=utcnow_iso)


# ---------------------------------------------------------------------------
# Auth security
# ---------------------------------------------------------------------------

class AuthThrottle(Base):
    """Attempt counters shared by every server instance. Keys are HMACs, so
    emails and IP addresses aren't stored. See throttle.py."""
    __tablename__ = "auth_throttles"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    reset_at: Mapped[float] = mapped_column(Float, index=True)  # Unix time


class ConfirmationCode(Base):
    """The current signup code for an unconfirmed account, stored hashed."""
    __tablename__ = "confirmation_codes"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[float] = mapped_column(Float)  # Unix time


class PasswordResetToken(Base):
    """A single-use link to set a new password. Only the SHA-256 of the
    token is stored; the token itself travels once, in the email."""
    __tablename__ = "password_reset_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[float] = mapped_column(Float)  # Unix time
    used_at: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # Unix time
