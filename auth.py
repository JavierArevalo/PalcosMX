"""
auth.py
Session-based authentication + onboarding (roadmap Screens 1-2) for Palcos.

- Passwords hashed with werkzeug (see models.User).
- Identity lives in Flask's server-signed session cookie: just user_id.
  Everything else (confirmed, owner profile status) is read from the
  database on every request, so approvals/rejections apply immediately.
- Email confirmation: a 6-digit code is generated at signup, stored hashed,
  expires after 15 minutes, and is emailed via notifications.py. Without
  RESEND_API_KEY, local dev and previews return it as
  `demo_confirmation_code`. Production never does.
- Password reset: POST /forgot-password emails a single-use link whose
  token is stored as a SHA-256 hash and expires after 60 minutes; the
  response never reveals whether the email has an account.
  POST /reset-password consumes it.
- Login, signup, confirmation and password reset are rate limited (see throttle.py).
- Unconfirmed users can log in and browse, but transactional writes
  (creating boxes/listings, accepting/rejecting, requesting, paying) are
  gated behind `confirmed_required`.
"""

from __future__ import annotations
import hashlib
import hmac
import math
import re
import secrets
import time
from functools import wraps

from flask import Blueprint, current_app, request, session, jsonify
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

import notifications
import security
import throttle
from booking_engine import UNVERIFIED_OWNER_MESSAGE, REJECTED_OWNER_MESSAGE
from db import db_session
from models import ConfirmationCode, PasswordResetToken, User
from throttle import HOUR, MINUTE, Rule

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# set in init_auth() — the engine instance lives in app.py
engine = None

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # hashing cost grows with length
MAX_NAME_LENGTH = 120
MAX_EMAIL_LENGTH = 254
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_LIFETIME = 15 * MINUTE
RESET_TOKEN_LIFETIME = 60 * MINUTE

LOGIN_BY_ACCOUNT_AND_IP = Rule("login-account-ip", 5, 15 * MINUTE)
LOGIN_BY_ACCOUNT = Rule("login-account", 20, HOUR)
LOGIN_BY_IP = Rule("login-ip", 50, 15 * MINUTE)
SIGNUP_BY_IP = Rule("signup-ip", 10, HOUR)
CONFIRM_BY_ACCOUNT = Rule("confirm-account", 5, 15 * MINUTE)
RESEND_BY_ACCOUNT = Rule("resend-account", 3, 15 * MINUTE)
RESEND_BY_IP = Rule("resend-ip", 20, HOUR)
FORGOT_BY_ACCOUNT = Rule("forgot-account", 3, 15 * MINUTE)
FORGOT_BY_IP = Rule("forgot-ip", 20, HOUR)
RESET_BY_IP = Rule("reset-ip", 20, HOUR)

INVALID_RESET_TOKEN_MESSAGE = "El enlace no es válido o ya venció. Solicita uno nuevo."
FORGOT_PASSWORD_MESSAGE = ("Si el correo existe, te enviamos un enlace para restablecer "
                           "tu contraseña.")

SOCIAL_PLATFORMS = ("instagram", "linkedin", "x", "facebook", "tiktok")

_dummy_hash = None


def init_auth(booking_engine):
    global engine
    engine = booking_engine


# ---------------------------------------------------------------------------
# Session helpers / decorators
# ---------------------------------------------------------------------------

def current_user() -> User | None:
    """The logged-in user, or None. A session pointing at a user that no
    longer exists (e.g. palcos.db was deleted) is treated as logged out."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db_session.get(User, user_id)
    if user is None:
        session.clear()
    return user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return jsonify({"error": "Log in first"}), 401
        return fn(*args, **kwargs)
    return wrapper


def owner_required(fn):
    """The account has started owner onboarding (any profile status except
    rejected). Enough to manage suites; publishing needs verified_owner_required."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify({"error": "Log in first"}), 401
        profile = user.owner_profile
        if profile is None:
            return jsonify({"error": "Activa tu perfil de propietario primero.",
                            "needs_owner_profile": True}), 403
        if not profile.can_create_boxes:
            return jsonify({"error": REJECTED_OWNER_MESSAGE,
                            "owner_status": profile.status}), 403
        return fn(*args, **kwargs)
    return wrapper


def verified_owner_required(fn):
    """Only verified owners may publish listings."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify({"error": "Log in first"}), 401
        profile = user.owner_profile
        if profile is None:
            return jsonify({"error": "Activa tu perfil de propietario primero.",
                            "needs_owner_profile": True}), 403
        if not profile.can_create_boxes:
            return jsonify({"error": REJECTED_OWNER_MESSAGE,
                            "owner_status": profile.status}), 403
        if not profile.is_verified:
            return jsonify({"error": UNVERIFIED_OWNER_MESSAGE,
                            "owner_status": profile.status}), 403
        return fn(*args, **kwargs)
    return wrapper


def confirmed_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify({"error": "Log in first"}), 401
        if not user.confirmed:
            return jsonify({"error": "Confirm your account first (check the code from signup)",
                            "needs_confirmation": True}), 403
        return fn(*args, **kwargs)
    return wrapper


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalize_email(value) -> str:
    return _text(value).lower()


def _too_many_attempts(wait: int):
    minutes = math.ceil(wait / 60)
    unit = "minuto" if minutes == 1 else "minutos"
    response = jsonify({"error": f"Demasiados intentos. Intenta de nuevo en {minutes} {unit}."})
    response.status_code = 429
    response.headers["Retry-After"] = str(wait)
    return response


def _blocked_for(*attempts) -> int:
    return max(throttle.retry_after(rule, identity) for rule, identity in attempts)


def _valid_password(password) -> bool:
    return (isinstance(password, str)
            and MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH)


def _password_length_error():
    return jsonify({"error": f"La contraseña debe tener entre {MIN_PASSWORD_LENGTH} "
                             f"y {MAX_PASSWORD_LENGTH} caracteres"}), 400


def _password_matches(user: User | None, password) -> bool:
    """Does the same hashing work for unknown emails, so response time doesn't
    reveal which emails have accounts."""
    global _dummy_hash
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LENGTH:
        password = ""
    if user is None:
        _dummy_hash = _dummy_hash or generate_password_hash(secrets.token_hex(16))
        check_password_hash(_dummy_hash, password)
        return False
    return user.check_password(password)


def _login(user: User) -> None:
    session.clear()
    session.permanent = True  # cookie lives for app.permanent_session_lifetime (see app.py)
    session["user_id"] = user.id


def _me_json(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "location": user.location,
        "social_media": user.social_media,
        "payment_method": user.payment_method,
        "confirmed": user.confirmed,
        "preferences": user.preferences,
        # null until the user starts owner onboarding; then {"status": ...}
        "owner": user.owner_profile.to_dict() if user.owner_profile else None,
    }


def _code_hash(user: User, code: str) -> str:
    message = f"{user.id}:{code}".encode()
    return hmac.new(current_app.secret_key.encode(), message, hashlib.sha256).hexdigest()


def _new_confirmation_code(user: User) -> str:
    """Screen-2: generate and email a 6-digit code (real send via Resend if
    configured; simulated/printed otherwise — see notifications.py). A new
    code replaces the previous one."""
    db_session.flush()
    code = f"{secrets.randbelow(1_000_000):06d}"
    db_session.merge(ConfirmationCode(user_id=user.id, code_hash=_code_hash(user, code),
                                      expires_at=time.time() + CODE_LIFETIME))
    notifications.send_confirmation_code_email(user, code)
    return code


def _confirmation_response(code: str) -> dict:
    """Returning the code would defeat the point of confirming an email, so
    this is limited to non-production environments without email delivery."""
    if notifications.resend.api_key:
        return {}
    if security.is_production():
        current_app.logger.error("RESEND_API_KEY is missing: confirmation codes can't be delivered")
        return {}
    return {"demo_confirmation_code": code}


# ---------------------------------------------------------------------------
# Routes — Screen 1 (create account) + Screen 2 (confirm)
# ---------------------------------------------------------------------------

@bp.post("/signup")
def signup():
    """One kind of account for everyone. A `role` field, if an old client
    still sends one, is ignored. Social accounts are optional here; they
    become required at the first rent request (see create_rent_request)."""
    ip = security.client_ip()
    wait = _blocked_for((SIGNUP_BY_IP, ip))
    if wait:
        return _too_many_attempts(wait)
    throttle.record(SIGNUP_BY_IP, ip)

    d = _body()
    name = _text(d.get("name"))
    email = _normalize_email(d.get("email"))
    password = d.get("password")
    missing = [f for f, value in (("name", name), ("email", email), ("password", password))
               if not value]
    if missing:
        return jsonify({"error": f"Missing field(s): {', '.join(missing)}"}), 400
    if len(name) > MAX_NAME_LENGTH:
        return jsonify({"error": "El nombre es demasiado largo"}), 400
    if len(email) > MAX_EMAIL_LENGTH or not EMAIL_PATTERN.match(email):
        return jsonify({"error": "Correo inválido"}), 400
    if not _valid_password(password):
        return _password_length_error()

    social_media = d.get("social_media")
    social_media = social_media if isinstance(social_media, dict) else {}
    social = {k: v for k, v in social_media.items() if isinstance(v, str) and v.strip()}

    if engine.get_user_by_email(email) is not None:
        return jsonify({"error": "An account with that email already exists"}), 409

    location = _text(d.get("location"))
    try:
        user = engine.create_account(name, email, password, location, social)
    except IntegrityError:
        db_session.rollback()
        return jsonify({"error": "An account with that email already exists"}), 409

    code = _new_confirmation_code(user)
    _login(user)
    return jsonify({**_me_json(user), **_confirmation_response(code)}), 201


@bp.post("/confirm")
@login_required
def confirm():
    user = current_user()
    if user.confirmed:
        return jsonify(_me_json(user))
    wait = _blocked_for((CONFIRM_BY_ACCOUNT, user.id))
    if wait:
        return _too_many_attempts(wait)

    stored = db_session.get(ConfirmationCode, user.id)
    if stored is None or stored.expires_at <= time.time():
        return jsonify({"error": "El código expiró. Solicita uno nuevo."}), 400
    submitted = _code_hash(user, _text(_body().get("code")))
    if not hmac.compare_digest(submitted, stored.code_hash):
        throttle.record(CONFIRM_BY_ACCOUNT, user.id)
        return jsonify({"error": "Invalid confirmation code"}), 400

    db_session.delete(stored)
    user.confirm_account()
    throttle.clear(CONFIRM_BY_ACCOUNT, user.id)
    return jsonify(_me_json(user))


@bp.post("/resend-code")
@login_required
def resend_code():
    user = current_user()
    if user.confirmed:
        return jsonify({"error": "Account is already confirmed"}), 400
    ip = security.client_ip()
    wait = _blocked_for((RESEND_BY_ACCOUNT, user.id), (RESEND_BY_IP, ip))
    if wait:
        return _too_many_attempts(wait)
    throttle.record(RESEND_BY_ACCOUNT, user.id)
    throttle.record(RESEND_BY_IP, ip)
    code = _new_confirmation_code(user)
    return jsonify(_confirmation_response(code))


# ---------------------------------------------------------------------------
# Routes — password reset
# ---------------------------------------------------------------------------

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_reset_token(user: User) -> str:
    """Replace any earlier link for this account with a fresh one and email it."""
    db_session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    token = secrets.token_urlsafe(32)
    db_session.add(PasswordResetToken(token_hash=_token_hash(token), user_id=user.id,
                                      expires_at=time.time() + RESET_TOKEN_LIFETIME))
    db_session.flush()
    notifications.send_password_reset_email(user, token)
    return token


@bp.post("/forgot-password")
def forgot_password():
    """Always answers the same way, so nobody can learn which emails have
    accounts. The per-email counter runs for unknown emails too."""
    d = _body()
    email = _normalize_email(d.get("email"))
    ip = security.client_ip()
    attempts = ((FORGOT_BY_ACCOUNT, email), (FORGOT_BY_IP, ip))
    wait = _blocked_for(*attempts)
    if wait:
        return _too_many_attempts(wait)
    for rule, identity in attempts:
        throttle.record(rule, identity)

    user = engine.get_user_by_email(email) if email else None
    if user is not None:
        _new_reset_token(user)
    return jsonify({"message": FORGOT_PASSWORD_MESSAGE})


@bp.post("/reset-password")
def reset_password():
    d = _body()
    ip = security.client_ip()
    wait = _blocked_for((RESET_BY_IP, ip))
    if wait:
        return _too_many_attempts(wait)

    token = _text(d.get("token"))
    stored = db_session.get(PasswordResetToken, _token_hash(token)) if token else None
    if stored is None or stored.used_at is not None or stored.expires_at <= time.time():
        throttle.record(RESET_BY_IP, ip)
        return jsonify({"error": INVALID_RESET_TOKEN_MESSAGE}), 400
    password = d.get("password")
    if not _valid_password(password):
        return _password_length_error()

    user = db_session.get(User, stored.user_id)
    if user is None:
        throttle.record(RESET_BY_IP, ip)
        return jsonify({"error": INVALID_RESET_TOKEN_MESSAGE}), 400
    # Counters use their own connection, so clear them before the session
    # takes SQLite's write lock (see throttle.py).
    throttle.clear(LOGIN_BY_ACCOUNT, user.email.lower())
    throttle.clear(LOGIN_BY_ACCOUNT_AND_IP, f"{user.email.lower()}|{ip}")
    throttle.clear(RESET_BY_IP, ip)
    user.set_password(password)
    stored.used_at = time.time()
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Routes — account capabilities (owner profile, social account, payment)
# ---------------------------------------------------------------------------

@bp.post("/owner-profile")
@login_required
def start_owner_profile():
    """Start owner onboarding: creates the current user's owner profile as
    `draft`, or returns the existing one. Safe to call repeatedly."""
    engine.ensure_owner_profile(current_user().id)
    return jsonify(_me_json(current_user()))


@bp.put("/social-media")
@login_required
def save_social_media():
    """Link (or update) one social account after signup. Owners vet renters
    through these, so the first rent request requires at least one — the
    frontend offers this inline when create_rent_request says so."""
    d = _body()
    platform = _text(d.get("platform")).lower()
    handle = _text(d.get("handle"))
    if platform not in SOCIAL_PLATFORMS:
        return jsonify({"error": f"platform must be one of: {', '.join(SOCIAL_PLATFORMS)}"}), 400
    if not handle:
        return jsonify({"error": "Escribe tu usuario de la red social."}), 400
    user = current_user()
    user.connect_social_media(platform, handle)
    return jsonify(_me_json(user))


@bp.post("/payment-method")
@login_required
def connect_payment_method():
    """Owner onboarding step 1: connect a payment method. Simulated —
    no real Stripe call, same spirit as the simulated email confirmation
    elsewhere in this prototype."""
    d = _body()
    provider = d.get("provider", "stripe")
    token = d.get("token") or f"tok_demo_{secrets.token_hex(4)}"
    user = current_user()
    user.connect_payment_method(provider, token)
    return jsonify(_me_json(user))


# ---------------------------------------------------------------------------
# Routes — login / logout / me
# ---------------------------------------------------------------------------

@bp.post("/login")
def login():
    d = _body()
    email = _normalize_email(d.get("email"))
    ip = security.client_ip()
    attempts = ((LOGIN_BY_ACCOUNT_AND_IP, f"{email}|{ip}"), (LOGIN_BY_ACCOUNT, email),
                (LOGIN_BY_IP, ip))
    wait = _blocked_for(*attempts)
    if wait:
        return _too_many_attempts(wait)

    user = engine.get_user_by_email(email) if email else None
    if not _password_matches(user, d.get("password")):
        for rule, identity in attempts:
            throttle.record(rule, identity)
        return jsonify({"error": "Invalid email or password"}), 401

    throttle.clear(LOGIN_BY_ACCOUNT_AND_IP, f"{email}|{ip}")
    _login(user)
    return jsonify(_me_json(user))


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/me")
def me():
    user = current_user()
    if user is None:
        return jsonify({"error": "Not logged in"}), 401
    return jsonify(_me_json(user))
