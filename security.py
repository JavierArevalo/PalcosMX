"""
security.py
Environment detection, session key checks, CSRF protection, and response
headers. Kept apart from auth.py because it applies to every request.
"""
import os
from urllib.parse import urlsplit

from flask import jsonify, request

DEV_SECRET_KEY = "dev-only-secret-change-me"
MIN_SECRET_KEY_LENGTH = 32


def is_production() -> bool:
    return (os.environ.get("VERCEL_ENV") == "production"
            or os.environ.get("PALCOS_ENV") == "production")


def is_deployed() -> bool:
    """True anywhere that isn't a developer's machine, previews included."""
    return is_production() or bool(os.environ.get("VERCEL_ENV"))


def session_secret_key() -> str:
    """The session signing key. The development default is public, so a
    deployed app refuses to start with it rather than accept forged cookies."""
    key = os.environ.get("PALCOS_SECRET_KEY", "")
    if not is_deployed():
        return key or DEV_SECRET_KEY
    if len(key) < MIN_SECRET_KEY_LENGTH or key == DEV_SECRET_KEY:
        raise RuntimeError(
            f"PALCOS_SECRET_KEY must be a private value of at least "
            f"{MIN_SECRET_KEY_LENGTH} characters in deployed environments.")
    return key


def client_ip() -> str:
    """The caller's address. Vercel sets this header itself, so a client can't
    spoof it. Other headers aren't trusted, since anyone can send them."""
    if os.environ.get("VERCEL_ENV"):
        forwarded = request.headers.get("X-Vercel-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def cookie_settings() -> dict:
    return {
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": is_deployed(),
    }


def _same_origin() -> bool:
    fetch_site = request.headers.get("Sec-Fetch-Site")
    if fetch_site:
        return fetch_site in ("same-origin", "none")
    # Older browsers: compare Origin with the host the request arrived on.
    # Requests with neither header aren't from a browser, so they carry no
    # ambient cookie to abuse.
    origin = request.headers.get("Origin")
    if not origin:
        return True
    host = request.headers.get("X-Forwarded-Host") or request.host
    return urlsplit(origin).netloc == host


def csrf_protect():
    """Reject state-changing requests that a browser marks as cross-site."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if not _same_origin():
        return jsonify({"error": "Cross-site request blocked"}), 403
    return None


def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.path.startswith("/api/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response
