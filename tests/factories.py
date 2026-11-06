"""Builds bookings for tests through the engine, the way the API does."""
import datetime
import uuid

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
