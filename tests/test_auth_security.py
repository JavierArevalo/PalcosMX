"""Rate limits, confirmation codes, and account input rules."""
import time

import pytest

import auth
import db
import notifications
from models import ConfirmationCode, User


def login(client, email, password="wrong-password", **headers):
    return client.post("/api/auth/login", json={"email": email, "password": password},
                       headers=headers)


def wrong_code(account):
    return "000000" if account["demo_confirmation_code"] != "000000" else "111111"


# Login ---------------------------------------------------------------------

def test_login_blocks_repeated_failures(client, account):
    for _ in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit):
        assert login(client, account["email"]).status_code == 401
    response = login(client, account["email"])
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_blocked_login_rejects_even_the_right_password(client, account):
    for _ in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit):
        login(client, account["email"])
    assert login(client, account["email"], account["password"]).status_code == 429


def test_success_clears_failed_attempts(client, account):
    for _ in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit - 1):
        login(client, account["email"])
    assert login(client, account["email"], account["password"]).status_code == 200
    assert login(client, account["email"]).status_code == 401


def test_changing_email_case_does_not_reset_the_limit(client, account):
    for _ in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit):
        login(client, account["email"])
    assert login(client, account["email"].upper()).status_code == 429


def test_failed_attempts_survive_the_request_rollback(client, account):
    login(client, account["email"])
    with db.engine.connect() as connection:
        rows = connection.execute(auth.throttle._table.select()).fetchall()
    # Three login rules, plus the signup counter from the fixture.
    assert len(rows) == 4


def test_ip_limit_covers_many_accounts(client):
    for i in range(auth.LOGIN_BY_IP.limit):
        login(client, f"person{i}@example.com")
    assert login(client, "another@example.com").status_code == 429


def test_unknown_email_does_the_same_password_work(client, monkeypatch):
    calls = []
    real = auth.check_password_hash
    monkeypatch.setattr(auth, "check_password_hash", lambda *a: calls.append(a) or real(*a))
    response = login(client, "nobody@example.com")
    assert response.status_code == 401
    assert len(calls) == 1


@pytest.mark.parametrize("body", [
    {"email": 5, "password": 5}, {"email": ["a"], "password": {"a": 1}},
    ["not", "an", "object"], {}])
def test_malformed_login_is_rejected_cleanly(client, body):
    assert client.post("/api/auth/login", json=body).status_code == 401


def test_very_long_password_is_rejected(client, account):
    assert login(client, account["email"], "x" * 100_000).status_code == 401


def test_login_ignores_email_case(client, account):
    assert login(client, account["email"].upper(), account["password"]).status_code == 200


def test_login_finds_older_mixed_case_emails(client):
    user = auth.engine.create_renter_account("Vieja", "Vieja@Example.com", "old-password", "", {})
    auth.db_session.commit()
    assert user.email == "Vieja@Example.com"
    assert login(client, "vieja@example.com", "old-password").status_code == 200


# Signup --------------------------------------------------------------------

def test_signup_is_rate_limited(client, signup_data):
    for i in range(auth.SIGNUP_BY_IP.limit):
        client.post("/api/auth/signup", json={**signup_data, "email": f"bad{i}"})
    assert client.post("/api/auth/signup", json=signup_data).status_code == 429


@pytest.mark.parametrize("field,value", [
    ("password", "short"), ("password", "x" * 129), ("password", 12345678),
    ("email", "not-an-email"), ("email", "a@b"), ("email", 5), ("name", "x" * 121)])
def test_signup_rejects_invalid_values(client, signup_data, field, value):
    assert client.post("/api/auth/signup", json={**signup_data, field: value}).status_code == 400


def test_signup_stores_emails_in_lowercase(client, signup_data):
    email = signup_data["email"].upper()
    response = client.post("/api/auth/signup", json={**signup_data, "email": email})
    assert response.get_json()["email"] == email.lower()


def test_email_uniqueness_ignores_case(client, account, signup_data):
    response = client.post("/api/auth/signup", json={
        **signup_data, "email": account["email"].upper()})
    assert response.status_code == 409


# Confirmation codes --------------------------------------------------------

def test_codes_are_stored_hashed(client, account):
    stored = auth.db_session.get(ConfirmationCode, account["id"])
    assert account["demo_confirmation_code"] not in stored.code_hash
    assert auth.db_session.get(User, account["id"]).confirmation_code is None


def test_expired_code_is_rejected(client, account):
    stored = auth.db_session.get(ConfirmationCode, account["id"])
    stored.expires_at = time.time() - 1
    auth.db_session.commit()
    response = client.post("/api/auth/confirm", json={"code": account["demo_confirmation_code"]})
    assert response.status_code == 400
    assert "expiró" in response.get_json()["error"]


def test_code_guessing_is_blocked(client, account):
    for _ in range(auth.CONFIRM_BY_ACCOUNT.limit):
        response = client.post("/api/auth/confirm", json={"code": wrong_code(account)})
        assert response.status_code == 400
    response = client.post("/api/auth/confirm", json={"code": account["demo_confirmation_code"]})
    assert response.status_code == 429


def test_a_code_works_once(client, account):
    client.post("/api/auth/confirm", json={"code": account["demo_confirmation_code"]})
    auth.db_session.expire_all()
    assert auth.db_session.get(ConfirmationCode, account["id"]) is None


def test_new_code_replaces_the_old_one(client, account):
    old = account["demo_confirmation_code"]
    new = client.post("/api/auth/resend-code").get_json()["demo_confirmation_code"]
    if new != old:
        assert client.post("/api/auth/confirm", json={"code": old}).status_code == 400
    assert client.post("/api/auth/confirm", json={"code": new}).status_code == 200


def test_resending_is_rate_limited(client, account):
    for _ in range(auth.RESEND_BY_ACCOUNT.limit):
        assert client.post("/api/auth/resend-code").status_code == 200
    assert client.post("/api/auth/resend-code").status_code == 429


@pytest.mark.parametrize("code", [123456, None, ["123456"], {"a": 1}])
def test_malformed_codes_are_rejected_cleanly(client, account, code):
    assert client.post("/api/auth/confirm", json={"code": code}).status_code == 400


# Code exposure -------------------------------------------------------------

def test_production_never_returns_the_code(client, signup_data, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    response = client.post("/api/auth/signup", json=signup_data)
    assert response.status_code == 201
    assert "demo_confirmation_code" not in response.get_json()


def test_production_resend_never_returns_the_code(client, account, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert "demo_confirmation_code" not in client.post("/api/auth/resend-code").get_json()


def test_real_email_delivery_hides_the_code(client, signup_data, monkeypatch):
    sent = []
    monkeypatch.setattr(notifications.resend, "api_key", "test-key")
    monkeypatch.setattr(notifications.resend.Emails, "send", sent.append)
    response = client.post("/api/auth/signup", json=signup_data)
    assert "demo_confirmation_code" not in response.get_json()
    assert len(sent) == 1


def test_preview_keeps_showing_the_code_without_email(client, signup_data, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    response = client.post("/api/auth/signup", json=signup_data)
    assert "demo_confirmation_code" in response.get_json()


# Client address ------------------------------------------------------------

def test_client_cannot_spoof_its_address_locally(client, account):
    for i in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit):
        login(client, account["email"], **{"X-Forwarded-For": f"10.0.0.{i}",
                                           "X-Vercel-Forwarded-For": f"10.0.1.{i}"})
    assert login(client, account["email"]).status_code == 429
