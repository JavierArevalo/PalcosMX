"""Session key, cookie, CSRF, and header protections."""
import pytest

import security


def post_logout(client, **headers):
    return client.post("/api/auth/logout", headers=headers)


@pytest.mark.parametrize("site", ["same-origin", "none"])
def test_same_origin_requests_are_allowed(client, site):
    assert post_logout(client, **{"Sec-Fetch-Site": site}).status_code == 200


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_cross_site_requests_are_blocked(client, site):
    assert post_logout(client, **{"Sec-Fetch-Site": site}).status_code == 403


def test_foreign_origin_is_blocked_without_fetch_metadata(client):
    assert post_logout(client, Origin="https://evil.example").status_code == 403


def test_matching_origin_is_allowed_without_fetch_metadata(client):
    assert post_logout(client, Origin="http://localhost").status_code == 200


def test_forwarded_host_is_used_behind_a_proxy(client):
    response = post_logout(client, Origin="https://palcos.example",
                           **{"X-Forwarded-Host": "palcos.example"})
    assert response.status_code == 200


def test_reads_are_not_blocked(client):
    response = client.get("/api/stadiums", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200


def test_session_cookie_flags(client, signup_data):
    cookie = client.post("/api/auth/signup", json=signup_data).headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_deployed_cookies_are_secure(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert security.cookie_settings()["SESSION_COOKIE_SECURE"] is True


def test_local_cookies_work_over_http(monkeypatch):
    assert security.cookie_settings()["SESSION_COOKIE_SECURE"] is False


@pytest.mark.parametrize("env,value", [
    ("VERCEL_ENV", "production"), ("VERCEL_ENV", "preview"), ("PALCOS_ENV", "production")])
@pytest.mark.parametrize("key", ["", security.DEV_SECRET_KEY, "too-short"])
def test_deployed_app_refuses_a_weak_key(monkeypatch, env, value, key):
    monkeypatch.setenv(env, value)
    monkeypatch.setenv("PALCOS_SECRET_KEY", key)
    with pytest.raises(RuntimeError):
        security.session_secret_key()


def test_deployed_app_accepts_a_strong_key(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("PALCOS_SECRET_KEY", "x" * 64)
    assert security.session_secret_key() == "x" * 64


def test_local_development_keeps_working_without_a_key(monkeypatch):
    monkeypatch.delenv("PALCOS_SECRET_KEY", raising=False)
    assert security.session_secret_key() == security.DEV_SECRET_KEY


def test_security_headers(client):
    headers = client.get("/api/stadiums").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


def test_auth_responses_are_not_cached(client):
    assert client.get("/api/auth/me").headers["Cache-Control"] == "no-store"


def test_stadiums_cannot_be_created_through_the_api(client):
    response = client.post("/api/stadiums", json={"name": "Falso", "city": "Nada"})
    assert response.status_code == 405
