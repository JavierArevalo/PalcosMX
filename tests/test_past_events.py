"""A date that has passed can't be listed, requested or accepted."""
import pytest

import payments
from db import db_session
from factories import engine, in_days, published_box, request_for


@pytest.fixture(autouse=True)
def rollback():
    yield
    db_session.rollback()


def listed_dates():
    return {entry["listing"].date for entry in engine.available_boxes()}


def add_past_listing(box, date):
    box.add_listing(date, 5000, None, "Ya pasó")
    db_session.flush()


def test_feed_hides_past_dates_and_keeps_today():
    box = published_box(in_days(5))
    add_past_listing(box, in_days(-1))
    add_past_listing(box, payments.today())
    dates = listed_dates()
    assert in_days(-1) not in dates
    assert payments.today() in dates and in_days(5) in dates


@pytest.mark.parametrize("feed", ["/api/feed/available", "/api/feed/best-deals"])
def test_api_feeds_have_no_past_dates(client, feed):
    today = payments.today()
    assert all(entry["date"] >= today for entry in client.get(feed).get_json())


def test_seed_listings_are_upcoming(client):
    assert client.get("/api/feed/available").get_json()


def test_owner_cannot_publish_a_past_date():
    box = published_box(in_days(5))
    with pytest.raises(ValueError):
        engine.add_listing(box.id, in_days(-1), 5000)


def test_renter_cannot_request_a_past_date():
    box = published_box(in_days(5))
    add_past_listing(box, in_days(-1))
    with pytest.raises(ValueError):
        request_for(box, in_days(-1))


def test_owner_cannot_accept_after_the_date_passed():
    date = in_days(5)
    request = request_for(published_box(date), date)
    request.date = in_days(-1)
    with pytest.raises(ValueError):
        engine.accept_booking(request.id)
    assert request.status == "pending"
