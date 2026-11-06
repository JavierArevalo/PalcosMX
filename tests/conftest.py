"""Shared test setup. app.py reads the database URL and seeds at import time,
so the environment has to be set before anything imports it."""
import os
import tempfile
import uuid

_tmp = tempfile.mkdtemp(prefix="palcos-tests-")
os.environ["PALCOS_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["PALCOS_SEED_PASSWORD"] = "seed-password-for-tests"
os.environ["RESEND_API_KEY"] = ""
# Never talk to Stripe from tests, even if a .env with a key is present
# (load_dotenv does not override variables that are already set).
os.environ["STRIPE_SECRET_KEY"] = ""
os.environ["STRIPE_WEBHOOK_SECRET"] = ""
for name in ("VERCEL", "VERCEL_ENV", "PALCOS_ENV"):
    os.environ.pop(name, None)

import pytest  # noqa: E402

import app as palcos  # noqa: E402
import db  # noqa: E402
from models import AuthThrottle  # noqa: E402


@pytest.fixture(autouse=True)
def reset_rate_limits():
    yield
    with db.engine.begin() as connection:
        connection.execute(AuthThrottle.__table__.delete())


@pytest.fixture
def client():
    return palcos.app.test_client()


@pytest.fixture
def signup_data():
    return {
        "role": "renter",
        "name": "Ana Prueba",
        "email": f"{uuid.uuid4().hex}@example.com",
        "password": "correct-horse-battery",
        "social_media": {"instagram": "@ana"},
    }


@pytest.fixture
def account(client, signup_data):
    """A signed-up, logged-in, unconfirmed account."""
    response = client.post("/api/auth/signup", json=signup_data)
    assert response.status_code == 201
    return {**signup_data, **response.get_json()}
