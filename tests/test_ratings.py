"""Ratings shown on listings come from real renters only."""
import pytest

from db import db_session
from factories import accepted, engine
from models import RentRequest


@pytest.fixture(autouse=True)
def rollback():
    yield
    db_session.rollback()


def test_seed_reviews_do_not_count():
    seeded = db_session.query(RentRequest).filter_by(listing_id="seed-review").first()
    assert seeded is not None
    assert seeded.box_id not in engine.box_ratings()


def test_real_survey_counts():
    request = accepted()
    request.survey = {"box_experience": 4}
    db_session.flush()
    assert engine.box_ratings()[request.box_id] == {"rating": 4.0, "review_count": 1}
