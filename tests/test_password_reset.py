"""Forgot-password links: same answer for every email, single use, expiry,
and rate limits."""
import time

import pytest

import auth
import notifications
from models import PasswordResetToken

NEW_PASSWORD = "a-brand-new-password"


@pytest.fixture
def sent(monkeypatch):
    """Capture reset emails instead of printing them; yields (user, token) pairs."""
    captured = []
    monkeypatch.setattr(notifications, "send_password_reset_email",
                        lambda user, token: captured.append((user.email, token)))
    return captured


def forgot(client, email, **headers):
    return client.post("/api/auth/forgot-password", json={"email": email}, headers=headers)


def reset(client, token, password=NEW_PASSWORD):
    return client.post("/api/auth/reset-password", json={"token": token, "password": password})


def login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def request_token(client, account, sent):
    assert forgot(client, account["email"]).status_code == 200
    assert sent[-1][0] == account["email"]
    return sent[-1][1]


# Requesting a link ---------------------------------------------------------

def test_unknown_email_gets_the_same_answer(client, account, sent):
    known = forgot(client, account["email"])
    unknown = forgot(client, "nobody-here@example.com")
    assert known.status_code == unknown.status_code == 200
    assert known.get_json() == unknown.get_json()
    assert known.get_json()["message"] == auth.FORGOT_PASSWORD_MESSAGE
    assert [email for email, _ in sent] == [account["email"]]


def test_only_the_token_hash_is_stored(client, account, sent):
    token = request_token(client, account, sent)
    rows = auth.db_session.query(PasswordResetToken).filter_by(user_id=account["id"]).all()
    assert len(rows) == 1
    assert token not in rows[0].token_hash
    assert rows[0].token_hash == auth._token_hash(token)
    assert rows[0].expires_at == pytest.approx(time.time() + auth.RESET_TOKEN_LIFETIME, abs=5)


def test_a_new_link_replaces_the_previous_one(client, account, sent):
    first = request_token(client, account, sent)
    second = request_token(client, account, sent)
    assert reset(client, first).status_code == 400
    assert reset(client, second).status_code == 200


# Using a link --------------------------------------------------------------

def test_valid_link_changes_the_password(client, account, sent):
    token = request_token(client, account, sent)
    client.post("/api/auth/logout")
    assert reset(client, token).status_code == 200
    assert login(client, account["email"], account["password"]).status_code == 401
    assert login(client, account["email"], NEW_PASSWORD).status_code == 200


def test_link_is_single_use(client, account, sent):
    token = request_token(client, account, sent)
    assert reset(client, token).status_code == 200
    response = reset(client, token, "yet-another-password")
    assert response.status_code == 400
    assert response.get_json()["error"] == auth.INVALID_RESET_TOKEN_MESSAGE
    client.post("/api/auth/logout")
    assert login(client, account["email"], NEW_PASSWORD).status_code == 200


def test_expired_link_is_rejected(client, account, sent):
    token = request_token(client, account, sent)
    stored = auth.db_session.get(PasswordResetToken, auth._token_hash(token))
    stored.expires_at = time.time() - 1
    auth.db_session.commit()
    response = reset(client, token)
    assert response.status_code == 400
    assert response.get_json()["error"] == auth.INVALID_RESET_TOKEN_MESSAGE
    client.post("/api/auth/logout")
    assert login(client, account["email"], account["password"]).status_code == 200


def test_garbage_token_is_rejected(client):
    assert reset(client, "not-a-token").status_code == 400
    assert reset(client, "").status_code == 400
    assert client.post("/api/auth/reset-password", json={}).status_code == 400


def test_short_password_keeps_the_link_usable(client, account, sent):
    token = request_token(client, account, sent)
    response = reset(client, token, "short")
    assert response.status_code == 400
    assert "entre 8 y 128" in response.get_json()["error"]
    assert reset(client, token).status_code == 200


def test_reset_clears_the_login_lockout(client, account, sent):
    token = request_token(client, account, sent)
    for _ in range(auth.LOGIN_BY_ACCOUNT_AND_IP.limit):
        assert login(client, account["email"], "wrong-password").status_code == 401
    assert login(client, account["email"], account["password"]).status_code == 429
    assert reset(client, token).status_code == 200
    assert login(client, account["email"], NEW_PASSWORD).status_code == 200


# Rate limits ---------------------------------------------------------------

def test_repeated_requests_for_one_email_are_throttled(client, account, sent):
    for _ in range(auth.FORGOT_BY_ACCOUNT.limit):
        assert forgot(client, account["email"]).status_code == 200
    response = forgot(client, account["email"])
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert len(sent) == auth.FORGOT_BY_ACCOUNT.limit


def test_unknown_emails_are_throttled_the_same_way(client, sent):
    for _ in range(auth.FORGOT_BY_ACCOUNT.limit):
        assert forgot(client, "ghost@example.com").status_code == 200
    assert forgot(client, "ghost@example.com").status_code == 429
    assert sent == []


def test_ip_limit_covers_many_emails(client, sent):
    for i in range(auth.FORGOT_BY_IP.limit):
        assert forgot(client, f"person{i}@example.com").status_code == 200
    assert forgot(client, "one-more@example.com").status_code == 429


def test_token_guessing_is_throttled(client):
    for _ in range(auth.RESET_BY_IP.limit):
        assert reset(client, "guess").status_code == 400
    assert reset(client, "guess").status_code == 429
