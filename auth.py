"""
auth.py
Session-based authentication + onboarding (roadmap Screens 1-2) for Palcos.

- Passwords hashed with werkzeug (see models.User).
- Identity lives in Flask's server-signed session cookie: user_id + role.
- Email confirmation: a 6-digit code is generated at signup, stored hashed,
  expires after 15 minutes, and is emailed via notifications.py. Without
  RESEND_API_KEY, local dev and previews return it as
  `demo_confirmation_code`. Production never does.
- Login, signup, and confirmation are rate limited (see throttle.py).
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
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

import notifications
import security
import throttle
from db import db_session
from models import ConfirmationCode, User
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

LOGIN_BY_ACCOUNT_AND_IP = Rule("login-account-ip", 5, 15 * MINUTE)
LOGIN_BY_ACCOUNT = Rule("login-account", 20, HOUR)
LOGIN_BY_IP = Rule("login-ip", 50, 15 * MINUTE)
SIGNUP_BY_IP = Rule("signup-ip", 10, HOUR)
CONFIRM_BY_ACCOUNT = Rule("confirm-account", 5, 15 * MINUTE)
RESEND_BY_ACCOUNT = Rule("resend-account", 3, 15 * MINUTE)
RESEND_BY_IP = Rule("resend-ip", 20, HOUR)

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


def role_required(role: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if user is None:
                return jsonify({"error": "Log in first"}), 401
            if user.role != role:
                return jsonify({"error": f"This action requires a {role} account"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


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
    session["role"] = user.role


def _me_json(user: User) -> dict:
    out = {
        "id": user.id,
        "role": user.role,
        "name": user.name,
        "email": user.email,
        "location": user.location,
        "social_media": user.social_media,
        "payment_method": user.payment_method,
        "confirmed": user.confirmed,
    }
    if user.role == "renter":
        out["preferences"] = user.preferences
    return out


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
    ip = security.client_ip()
    wait = _blocked_for((SIGNUP_BY_IP, ip))
    if wait:
        return _too_many_attempts(wait)
    throttle.record(SIGNUP_BY_IP, ip)

    d = _body()
    role = d.get("role")
    if role not in ("owner", "renter"):
        return jsonify({"error": "role must be 'owner' or 'renter'"}), 400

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
    if (not isinstance(password, str)
            or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH):
        return jsonify({"error": f"La contraseña debe tener entre {MIN_PASSWORD_LENGTH} "
                                 f"y {MAX_PASSWORD_LENGTH} caracteres"}), 400

    social_media = d.get("social_media")
    social_media = social_media if isinstance(social_media, dict) else {}
    social = {k: v for k, v in social_media.items() if isinstance(v, str) and v.strip()}
    # Roadmap: renters must link at least one social account so owners can
    # vet who they're renting to.
    if role == "renter" and not social:
        return jsonify({"error": "Renters must link at least one social media account"}), 400

    if engine.get_user_by_email(email) is not None:
        return jsonify({"error": "An account with that email already exists"}), 409

    location = _text(d.get("location"))
    try:
        if role == "owner":
            user = engine.create_owner_account(name, email, password, location, social)
        else:
            user = engine.create_renter_account(name, email, password, location, social)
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

@bp.post("/payment-method")
@login_required
def connect_payment_method():
    """Owner onboarding step 1: connect a payment method. Simulated —
    no real Stripe call, same spirit as the simulated email confirmation
    elsewhere in this prototype."""
    d = request.json or {}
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
