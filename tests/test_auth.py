"""Baseline behavior of the auth endpoints."""


def test_signup_creates_a_logged_in_unconfirmed_account(account, client):
    assert account["confirmed"] is False
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["email"] == account["email"]


def test_duplicate_email_is_rejected(client, account, signup_data):
    assert client.post("/api/auth/signup", json=signup_data).status_code == 409


def test_login_with_correct_password(client, account):
    client.post("/api/auth/logout")
    response = client.post("/api/auth/login", json={
        "email": account["email"], "password": account["password"]})
    assert response.status_code == 200


def test_login_with_wrong_password(client, account):
    response = client.post("/api/auth/login", json={
        "email": account["email"], "password": "wrong-password"})
    assert response.status_code == 401
    assert response.get_json()["error"] == "Invalid email or password"


def test_logout_ends_the_session(client, account):
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_confirm_with_the_right_code(client, account):
    response = client.post("/api/auth/confirm", json={
        "code": account["demo_confirmation_code"]})
    assert response.status_code == 200
    assert response.get_json()["confirmed"] is True


def test_confirm_with_the_wrong_code(client, account):
    wrong = "000000" if account["demo_confirmation_code"] != "000000" else "111111"
    assert client.post("/api/auth/confirm", json={"code": wrong}).status_code == 400


def test_unconfirmed_accounts_cannot_create_requests(client, account):
    response = client.post("/api/requests", json={})
    assert response.status_code == 403
    assert response.get_json()["needs_confirmation"] is True
