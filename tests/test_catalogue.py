"""The stadium catalogue and demo listings that never go stale."""
import datetime

import app as palcos
import payments
import stadiums
from booking_engine import BookingEngine
from db import db_session
from models import Listing, PrivateBox, Stadium


def test_catalogue_is_loaded_and_idempotent():
    names = set(db_session.scalars(Stadium.__table__.select().with_only_columns(Stadium.name)))
    assert {n for n, *_ in stadiums.CATALOGUE} <= names
    assert stadiums.ensure_stadiums() == 0
    assert len(palcos.app.test_client().get("/api/stadiums").get_json()) >= len(stadiums.CATALOGUE)


def test_past_demo_listings_move_forward_real_ones_do_not():
    engine = BookingEngine()
    demo_box = db_session.scalars(PrivateBox.__table__.select().with_only_columns(PrivateBox.id)
                                  .where(PrivateBox.is_seed_data.is_(True))).first()
    box = db_session.get(PrivateBox, demo_box)
    past = (datetime.date.fromisoformat(payments.today()) - datetime.timedelta(days=30)).isoformat()
    box.available_dates.append(Listing(date=past, price=100, capacity=box.capacity,
                                       stadium_id=box.stadium_id, location_in_stadium="", description="old"))
    # a real owner's listing in the past stays where it is
    real = db_session.scalars(PrivateBox.__table__.select().with_only_columns(PrivateBox.id)
                              .where(PrivateBox.is_seed_data.is_(False))).first()
    if real is None:
        owner = engine.create_account("Real", "real-cat@example.com", "password-123", "")
        engine.set_owner_status(owner.id, "verified")
        real = engine.create_private_box(owner.id, box.stadium_id, 10).id
    real_box = db_session.get(PrivateBox, real)
    real_box.available_dates.append(Listing(date=past, price=100, capacity=10, stadium_id=real_box.stadium_id,
                                            location_in_stadium="", description="real old"))
    db_session.commit()

    moved = engine.refresh_demo_listings()
    assert moved >= 1
    db_session.expire_all()
    floor = (datetime.date.fromisoformat(payments.today()) + datetime.timedelta(days=7)).isoformat()
    assert all(l.date >= floor for l in db_session.get(PrivateBox, demo_box).available_dates)
    assert any(l.date == past for l in db_session.get(PrivateBox, real).available_dates)


def test_open_ended_capacity_bucket():
    assert BookingEngine._capacity_in_bucket(45, "41+") and not BookingEngine._capacity_in_bucket(30, "41+")
    assert BookingEngine._capacity_in_bucket(15, "11-20")
