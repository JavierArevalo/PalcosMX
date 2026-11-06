"""
auth.py
Session-based authentication + onboarding (roadmap Screens 1-2) for Palcos.

- Passwords hashed with werkzeug (see models.User).
- Identity lives in Flask's server-signed session cookie: just user_id.
  Everything else (confirmed, owner profile status) is read from the
  database on every request, so approvals/rejections apply immediately.
- Email confirmation: a 6-digit code is generated at signup and emailed via
  notifications.py (real send if RESEND_API_KEY is set; otherwise printed
  and returned in the response as `demo_confirmation_code`, so local dev
  without a Resend key still works — see _new_confirmation_code).
- Unconfirmed users can log in and browse, but transactional writes
  (creating boxes/listings, accepting/rejecting, requesting, paying) are
  gated behind `confirmed_required`.
"""

from __future__ import annotations
import secrets
from functools import wraps

from flask import Blueprint, request, session, jsonify
from sqlalchemy.exc import IntegrityError

import notifications
from db import db_session
from booking_engine import UNVERIFIED_OWNER_MESSAGE, REJECTED_OWNER_MESSAGE
from models import User

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# set in init_auth() — the engine instance lives in app.py
engine = None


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


def _login(user: User) -> None:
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


def _new_confirmation_code(user: User) -> str:
    """Screen-2: generate and email a 6-digit code (real send via Resend if
    configured; simulated/printed otherwise — see notifications.py)."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    user.confirmation_code = code
    notifications.send_confirmation_code_email(user, code)
    return code


def _confirmation_response(code: str) -> dict:
    """Only include the code in the API response when there's no real email
    configured to deliver it — otherwise showing it here would defeat the
    point of confirming account ownership."""
    if not notifications.resend.api_key:
        return {"demo_confirmation_code": code}
    return {}


# ---------------------------------------------------------------------------
# Routes — Screen 1 (create account) + Screen 2 (confirm)
# ---------------------------------------------------------------------------

@bp.post("/signup")
def signup():
    """One kind of account for everyone. A `role` field, if an old client
    still sends one, is ignored. Social accounts are optional here; they
    become required at the first rent request (see create_rent_request)."""
    d = request.json or {}
    missing = [f for f in ("name", "email", "password") if not d.get(f)]
    if missing:
        return jsonify({"error": f"Missing field(s): {', '.join(missing)}"}), 400

    social = {k: v for k, v in (d.get("social_media") or {}).items() if v}
    try:
        user = engine.create_account(d["name"], d["email"], d["password"],
                                     d.get("location", ""), social)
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
    code = (request.json or {}).get("code", "").strip()
    if not code or code != user.confirmation_code:
        return jsonify({"error": "Invalid confirmation code"}), 400
    user.confirm_account()
    return jsonify(_me_json(user))


@bp.post("/resend-code")
@login_required
def resend_code():
    user = current_user()
    if user.confirmed:
        return jsonify({"error": "Account is already confirmed"}), 400
    code = _new_confirmation_code(user)
    return jsonify(_confirmation_response(code))

@bp.post("/owner-profile")
@login_required
def start_owner_profile():
    """Start owner onboarding: creates the current user's owner profile as
    `draft`, or returns the existing one. Safe to call repeatedly."""
    engine.ensure_owner_profile(current_user().id)
    return jsonify(_me_json(current_user()))


SOCIAL_PLATFORMS = ("instagram", "linkedin", "x", "facebook", "tiktok")


@bp.put("/social-media")
@login_required
def save_social_media():
    """Link (or update) one social account after signup. Owners vet renters
    through these, so the first rent request requires at least one — the
    frontend offers this inline when create_rent_request says so."""
    d = request.json or {}
    platform = (d.get("platform") or "").strip().lower()
    handle = (d.get("handle") or "").strip()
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
    d = request.json or {}
    user = engine.get_user_by_email(d.get("email", ""))
    if user is None or not user.check_password(d.get("password", "")):
        return jsonify({"error": "Invalid email or password"}), 401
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
