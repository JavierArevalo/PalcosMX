"""
app.py
Flask REST API for Palcos + server for the built React frontend.

Run:
    uv sync
    uv run python app.py
Then open http://localhost:5050

Frontend dev mode: `cd frontend && npm run dev` and open http://localhost:3000
(the Vite dev server proxies /api here). For production, build once with
`cd frontend && npm run build` — Flask serves frontend/dist below.
"""

import os
import secrets
import datetime
from datetime import timedelta

from flask import Flask, request, jsonify, send_from_directory
from db import db_session, init_db
from models import Stadium, RentRequest
from booking_engine import BookingEngine, MissingSocialMedia, StrandedPayment
import stadiums
import events
import ledger
import payments
import auth
import runner
import security
from auth import (current_user, login_required, confirmed_required,
                  owner_required, verified_owner_required)

FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist")

# static_folder=None: the SPA catch-all below serves frontend/dist itself
# (Flask's built-in static route would shadow deep links like /explorar).
app = Flask(__name__, static_folder=None)
# Signs the session cookie. Deployed environments must set PALCOS_SECRET_KEY.
app.secret_key = security.session_secret_key()
app.config.update(security.cookie_settings())
# Logged-in users stay logged in for 7 days (see auth._login: session.permanent = True).
app.permanent_session_lifetime = timedelta(days=7)
engine = BookingEngine()

auth.init_auth(engine)
app.register_blueprint(auth.bp)

init_db()

app.before_request(security.csrf_protect)
app.after_request(security.add_security_headers)


@app.after_request
def commit_on_success(response):
    """Unit of work: the request owns the transaction. Engine/auth code only
    flushes; nothing hits the database unless the request succeeds."""
    if response.status_code < 400:
        db_session.commit()
    else:
        db_session.rollback()
    return response


@app.teardown_appcontext
def shutdown_session(exception=None):
    # Also rolls back anything a crashed request left un-committed
    # (after_request is skipped on unhandled exceptions).
    db_session.remove()


# ---------------------------------------------------------------------------
# Demo seed data so the site isn't empty on first load (only when the
# database is empty — data persists in palcos.db across restarts).
# Runs as ONE transaction with a single commit at the end, so an interrupted
# startup leaves the database untouched instead of half-seeded.
# ---------------------------------------------------------------------------

def seed():
    # Never a fixed password: the repo history has been public, so a known
    # default would let anyone sign in to the demo accounts. Set
    # PALCOS_SEED_PASSWORD to choose one; otherwise these logins are unusable.
    seed_password = os.environ.get("PALCOS_SEED_PASSWORD") or secrets.token_urlsafe(24)

    if db_session.query(Stadium).count() > 0:
        return

    azteca = engine.create_stadium("Estadio Azteca", "Ciudad de México", 19.3029, -99.1505)
    monterrey = engine.create_stadium("Estadio de Monterrey", "Monterrey", 25.6693, -100.2442)
    jalisco = engine.create_stadium("Estadio Jalisco", "Guadalajara", 20.7014, -103.3396)
    # The rest of the catalogue is added by stadiums.ensure_stadiums() after seeding
    # (including the concert-only arenas — see ensure_concert_demo_box() below).

    # Demo owners: regular accounts with an already-verified owner profile,
    # so they can publish right away on a fresh database.
    owner_azteca = engine.create_account("Sofía Torres", "sofia@example.com", seed_password, "Mexico City")
    owner_monterrey = engine.create_account("Ricardo Elizondo", "ricardo@example.com", seed_password, "Monterrey")
    owner_jalisco = engine.create_account("Mariana Ochoa", "mariana@example.com", seed_password, "Guadalajara")
    for o in (owner_azteca, owner_monterrey, owner_jalisco):
        o.confirm_account()
        engine.set_owner_status(o.id, "verified", "Cuenta de demostración.")

    # Tag every seed-created stadium/owner as demo data so it's easy to
    # tell apart from (and later wipe independently of) real onboarded data.
    for s in (azteca, monterrey, jalisco):
        s.is_seed_data = True
    for o in (owner_azteca, owner_monterrey, owner_jalisco):
        o.is_seed_data = True

    def in_days(days):
        return (datetime.date.today() + timedelta(days=days)).isoformat()

    # Each tuple: (owner, stadium, capacity, location_in_stadium, description, listing_date, price, event_description)
    box_specs = [
        # Estadio Azteca — 4 palcos, cada uno en una ubicación distinta
        (owner_azteca, azteca, 12, "Ala Norte, Nivel 3", "Suite íntima con frente de cristal",
         in_days(21), 6500, "Clásico de Liga MX"),
        (owner_azteca, azteca, 20, "Ala Sur, Nivel 2", "Palco con terraza al aire libre",
         in_days(28), 9800, "Eliminatoria de Concacaf"),
        (owner_azteca, azteca, 35, "Ala Oriente, Nivel 4", "Suite de hospitalidad con bar privado",
         in_days(42), 15000, "Amistoso internacional del Tri"),
        (owner_azteca, azteca, 50, "Ala Poniente, Nivel 5 — Presidencial", "Suite de máximo nivel con personal dedicado",
         in_days(49), 19500, "Partido de preparación al Mundial"),

        # Estadio de Monterrey — 4 palcos, cada uno en una ubicación distinta
        (owner_monterrey, monterrey, 10, "Terraza Norte, Nivel 1", "Suite acogedora con gran visibilidad",
         in_days(25), 5200, "Partido de liga de Rayados"),
        (owner_monterrey, monterrey, 18, "Terraza Sur, Nivel 2", "Suite familiar con sala lounge",
         in_days(32), 8700, "Clásico Regiomontano"),
        (owner_monterrey, monterrey, 28, "Terraza Oriente, Nivel 3", "Suite con balcón exterior",
         in_days(39), 12500, "Partido de Liguilla"),
        (owner_monterrey, monterrey, 45, "Terraza Poniente, Nivel 4 — Skybox", "Skybox premium con catering completo",
         in_days(46), 18000, "Partido de Copa de Campeones"),

        # Estadio Jalisco — 4 palcos, cada uno en una ubicación distinta
        (owner_jalisco, jalisco, 14, "Tribuna Norte, Nivel 1", "Suite clásica, cerca de la cancha",
         in_days(23), 5900, "Partido de liga de Chivas"),
        (owner_jalisco, jalisco, 22, "Tribuna Sur, Nivel 2", "Suite con servicio de bar dedicado",
         in_days(30), 9500, "Clásico Tapatío"),
        (owner_jalisco, jalisco, 32, "Tribuna Oriente, Nivel 3", "Suite envolvente con dos pantallas",
         in_days(37), 13800, "Cuartos de final de Copa MX"),
        (owner_jalisco, jalisco, 50, "Tribuna Poniente, Nivel 4 — Suite VIP", "Suite VIP en lo alto del estadio, entrada de gala",
         in_days(44), 20000, "Amistoso internacional"),
    ]

    boxes = []
    for owner, stadium, capacity, location, box_desc, date, price, event_desc in box_specs:
        box = engine.create_private_box(owner.id, stadium.id, capacity=capacity,
                                         location_in_stadium=location, description=box_desc)
        box.is_seed_data = True
        engine.add_listing(box.id, date, price, description=event_desc)
        boxes.append(box)

    # A few completed stays with post-visit surveys so listings show real
    # ratings on a fresh database (the ratings on cards aggregate these).
    reviewer = engine.create_account(
        "Diego Aficionado", "diego@example.com", seed_password,
        "Ciudad de México", {"instagram": "@diegoaficionado"})
    reviewer.confirm_account()
    reviewer.is_seed_data = True
    seed_reviews = [
        # (box index, past date, price paid, box_experience, comment)
        (0, "2026-04-12", 6200, 5, "Vista espectacular y atención de primera."),
        (0, "2026-05-03", 6400, 4, "Gran experiencia, el acceso fue muy ágil."),
        (3, "2026-04-26", 19000, 5, "El palco presidencial vale cada peso."),
        (5, "2026-05-10", 8500, 4, "Muy cómodo para toda la familia."),
        (8, "2026-05-17", 5700, 5, "Cerquita de la cancha, ambiente increíble."),
        (10, "2026-05-24", 13500, 4, "Excelente suite, gran servicio de bar."),
    ]
    for idx, date, price, stars, comment in seed_reviews:
        db_session.add(RentRequest(
            box_id=boxes[idx].id, listing_id="seed-review", renter_id=reviewer.id,
            date=date, price=price, status="completed",
            survey={"box_experience": stars, "booking_experience": 5, "comments": comment},
        ))

    db_session.commit()


def ensure_concert_demo_box():
    """Arena Ciudad de México ships in stadiums.CATALOGUE, so ensure_stadiums()
    above adds it to any database, including one already seeded before it
    existed (production). But with no boxes it would still look empty to a
    renter — the explore/preferences screens only show stadiums with real
    availability. Adds one demo owner + 2 boxes there the same idempotent
    way, so an already-seeded database gets this too, not just a fresh one."""
    if engine.get_user_by_email("carlos@example.com") is not None:
        return
    arena = next((s for s in engine.list_stadiums() if s.name == "Arena Ciudad de México"), None)
    if arena is None:
        return
    seed_password = os.environ.get("PALCOS_SEED_PASSWORD") or secrets.token_urlsafe(24)
    owner = engine.create_account("Carlos Medina", "carlos@example.com", seed_password, "Ciudad de México")
    owner.confirm_account()
    engine.set_owner_status(owner.id, "verified", "Cuenta de demostración.")
    owner.is_seed_data = True

    def in_days(days):
        return (datetime.date.today() + timedelta(days=days)).isoformat()

    for capacity, location, box_desc, date, price, event_desc in [
        (10, "Nivel Club, Sección A", "Suite íntima con vista directa al escenario",
         in_days(35), 9000, "Concierto — gira internacional de pop"),
        (16, "Nivel Club, Sección C", "Suite con terraza y servicio de bar",
         in_days(50), 11500, "Festival de rock en español"),
    ]:
        box = engine.create_private_box(owner.id, arena.id, capacity=capacity,
                                         location_in_stadium=location, description=box_desc)
        box.is_seed_data = True
        engine.add_listing(box.id, date, price, description=event_desc)
    db_session.commit()


seed()
stadiums.ensure_stadiums()      # the full catalogue, also on databases seeded before it existed
ensure_concert_demo_box()       # same idea, for the one non-football venue's starter inventory
engine.refresh_demo_listings()  # demo palcos always show upcoming dates


# ---------------------------------------------------------------------------
# Website — serve the built React SPA (frontend/dist). Explicit /api routes
# outrank the catch-all in werkzeug, so the API is unaffected.
# ---------------------------------------------------------------------------

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def spa(path):
    if path.startswith("api/"):
        return jsonify({"error": "Not found"}), 404
    full = os.path.join(FRONTEND_DIST, path)
    if path and os.path.isfile(full):
        return send_from_directory(FRONTEND_DIST, path)
    if not os.path.isfile(os.path.join(FRONTEND_DIST, "index.html")):
        return ("Frontend no compilado: ejecuta `cd frontend && npm install && npm run build`", 503)
    return send_from_directory(FRONTEND_DIST, "index.html")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def entry_to_json(entry, ratings=None):
    box, listing = entry["box"], entry["listing"]
    stadium = engine.get_stadium(box.stadium_id)
    box_rating = (ratings or {}).get(box.id)
    plan = payments.plan_for(listing.price, listing.date)
    return {
        "listing_id": listing.listing_id,
        "date": listing.date,
        "price": listing.price,
        "capacity": listing.capacity,
        "description": listing.description,
        "box_id": box.id,
        "owner_id": box.owner_id,
        "box_description": box.description,
        "box_location": box.location_in_stadium,
        "stadium_id": box.stadium_id,
        "stadium_name": stadium.name if stadium else "",
        "stadium_city": stadium.city if stadium else "",
        "rating": box_rating["rating"] if box_rating else None,
        "review_count": box_rating["review_count"] if box_rating else 0,
        # What a renter actually pays today, not the full price — the
        # reservation-fee plan (payments.py) already lets most bookings start
        # at 20% down, but listing cards only ever showed the full total.
        "charge_now": plan["charge_now"],
        "payment_mode": plan["mode"],
    }


def feed_json(entries):
    """Serialize feed entries with per-box ratings attached (one aggregate
    query per request, not per entry)."""
    ratings = engine.box_ratings()
    return jsonify([entry_to_json(e, ratings) for e in entries])


def request_to_json(r):
    return {
        "id": r.id, "box_id": r.box_id, "renter_id": r.renter_id, "date": r.date,
        "price": r.price, "status": r.status, "reject_reason": r.reject_reason,
        "message": r.message, "event_type": r.event_type, "company": r.company,
        "expected_guests": r.expected_guests, "max_guests": r.max_guests,
        "needs_catering": r.needs_catering, "payment": r.payment,
        "instructions": r.instructions, "survey": r.survey,
        # What paying now would charge (accepted requests only) and what
        # cancelling now would refund — so the UI can say so before acting.
        "payment_plan": engine.payment_plan(r) if r.status == "accepted" else None,
        "cancellation": engine.cancellation_preview(r),
    }


def err(e, code=400):
    return jsonify({"error": str(e)}), code


# ---------------------------------------------------------------------------
# Stadiums
# ---------------------------------------------------------------------------

@app.get("/api/stadiums/<stadium_id>/events")
def api_stadium_events(stadium_id):
    """Known events at a stadium from today on (events.py calendar), so
    publishing a date can suggest the event. Unknown dates return nothing
    and the owner types the event."""
    stadium = engine.get_stadium(stadium_id)
    if stadium is None:
        return err("Unknown stadium", 404)
    return jsonify(events.upcoming(stadium.name, payments.today()))


@app.get("/api/stadiums")
def api_list_stadiums():
    return jsonify([s.to_dict() for s in engine.list_stadiums()])


# ---------------------------------------------------------------------------
# Owner suites (identity from session; owner capability = OwnerProfile, see auth.owner_required)
# ---------------------------------------------------------------------------

def _owned_box_or_error(box_id):
    """Load a box and verify it belongs to the session owner.
    Returns (box, None) or (None, error response)."""
    try:
        box = engine._get_box(box_id)
    except ValueError as e:
        return None, err(e, 404)
    if box.owner_id != current_user().id:
        return None, (jsonify({"error": "That box belongs to another owner"}), 403)
    return box, None


@app.post("/api/my/boxes")
@owner_required
@confirmed_required
def api_create_box():
    d = request.json or {}
    try:
        box = engine.create_private_box(current_user().id, d["stadium_id"], int(d["capacity"]),
                                         d.get("location_in_stadium", ""), d.get("description", ""))
        return jsonify(box.to_dict()), 201
    except (KeyError, ValueError) as e:
        return err(e)


@app.get("/api/my/boxes")
@owner_required
def api_my_boxes():
    return jsonify([box.to_dict() for box in current_user().boxes])


@app.post("/api/boxes/<box_id>/listings")
@verified_owner_required
@confirmed_required
def api_add_listing(box_id):
    box, error = _owned_box_or_error(box_id)
    if error:
        return error
    d = request.json or {}
    try:
        listing = engine.add_listing(box.id, d["date"], float(d["price"]),
                                      d.get("capacity"), d.get("description", ""),
                                      bool(d.get("is_private", False)))
        return jsonify(listing.to_dict()), 201
    except (KeyError, ValueError) as e:
        return err(e)


@app.get("/api/boxes/<box_id>/requests")
@owner_required
def api_box_requests(box_id):
    """Detailed requests for a box (optionally filtered to one date),
    including who requested, their message, and their booking history —
    the BoxRequest view, as opposed to /api/my/requests which returns the
    engine's lifecycle-level RentRequest objects."""
    box, error = _owned_box_or_error(box_id)
    if error:
        return error
    date = request.args.get("date")
    return jsonify([r.to_dict() for r in box.get_requests(date)])


@app.delete("/api/boxes/<box_id>/listings/<date>")
@owner_required
@confirmed_required
def api_remove_listing(box_id, date):
    box, error = _owned_box_or_error(box_id)
    if error:
        return error
    removed = engine.remove_listing(box.id, date)
    return jsonify({"removed": removed})


# ---------------------------------------------------------------------------
# My requests / preferences (any account, identity from session)
# ---------------------------------------------------------------------------

@app.get("/api/my/requests")
@login_required
def api_my_requests():
    """Requests the current user submitted AS A RENTER — regardless of
    whether they also own suites (see create_rent_request).
    Requests AGAINST an owner's own boxes live at /api/boxes/<id>/requests
    and /solicitudes instead."""
    reqs = engine.list_requests_for_renter(current_user().id)
    return jsonify([request_to_json(r) for r in reqs])


@app.put("/api/my/preferences")
@login_required
def api_save_preferences():
    """Screen 3: renter preferences. Accepts price_min/price_max (numbers),
    capacity_bucket, preferred_stadiums (stadium-id list), preferred_teams
    (string list), and optionally location (updates the profile field that
    filter_by_location reads)."""
    user = current_user()
    d = request.json or {}
    prefs = {}
    try:
        for key in ("price_min", "price_max"):
            if d.get(key) not in (None, ""):
                prefs[key] = float(d[key])
        if d.get("capacity_bucket"):
            prefs["capacity_bucket"] = str(d["capacity_bucket"])
        for key in ("preferred_stadiums", "preferred_teams"):
            if d.get(key) is not None:
                if not isinstance(d[key], list):
                    return err(f"{key} must be a list")
                prefs[key] = [str(v) for v in d[key]]
    except ValueError as e:
        return err(e)

    if d.get("location"):
        user.location = str(d["location"])

    r = engine.save_preferences(user.id, **prefs)
    return jsonify(r.to_dict())


# ---------------------------------------------------------------------------
# Feed / discovery
# ---------------------------------------------------------------------------

@app.get("/api/feed/available")
def api_feed_available():
    stadium_id = request.args.get("stadium_id")
    return feed_json(engine.available_boxes(stadium_id))


@app.get("/api/feed/suggest")
@login_required
def api_feed_suggest():
    return feed_json(engine.suggest_stadium(current_user().id))


@app.get("/api/feed/by-location")
@login_required
def api_feed_by_location():
    return feed_json(engine.filter_by_location(current_user().id))


@app.get("/api/feed/by-stadium/<stadium_id>")
def api_feed_by_stadium(stadium_id):
    sort_by = request.args.get("sort_by", "price")
    return feed_json(engine.filter_by_stadium(stadium_id, sort_by))


@app.get("/api/feed/best-deals")
def api_feed_best_deals():
    deals = engine.show_best_deals()
    ratings = engine.box_ratings()
    out = []
    for d in deals:
        j = entry_to_json(d, ratings)
        j["fair_value"] = d["fair_value"]
        j["discount"] = round(d["discount"], 2)
        out.append(j)
    return jsonify(out)


@app.get("/api/listings/<listing_id>")
def api_get_listing(listing_id):
    """A single listing by its own direct link — deliberately bypasses
    is_private (see engine.get_listing): this is the only way a private
    listing is ever reachable, and anyone with the link can view and
    request it. No stronger access control than the link itself, same as
    every other id in this app."""
    entry = engine.get_listing(listing_id)
    if entry is None:
        return err("Listing not found", 404)
    ratings = engine.box_ratings()
    return jsonify(entry_to_json(entry, ratings))


# ---------------------------------------------------------------------------
# Rent request lifecycle
# ---------------------------------------------------------------------------

def _owned_request_or_error(request_id):
    """Load a rent request and verify its box belongs to the session owner."""
    try:
        r = engine._get_request(request_id)
    except ValueError as e:
        return None, err(e, 404)
    if engine._get_box(r.box_id).owner_id != current_user().id:
        return None, (jsonify({"error": "That request is for another owner's box"}), 403)
    return r, None


def _renters_request_or_error(request_id):
    """Load a rent request and verify it belongs to the session renter."""
    try:
        r = engine._get_request(request_id)
    except ValueError as e:
        return None, err(e, 404)
    if r.renter_id != current_user().id:
        return None, (jsonify({"error": "That request belongs to another renter"}), 403)
    return r, None


@app.post("/api/requests")
@login_required
@confirmed_required
def api_create_request():
    d = request.json or {}
    try:
        r = engine.create_rent_request(
            current_user().id, d["box_id"], d["date"], d.get("message", ""),
            event_type=d["event_type"], company=d.get("company", ""),
            expected_guests=int(d["expected_guests"]), max_guests=int(d["max_guests"]),
            needs_catering=bool(d["needs_catering"]),
        )
        return jsonify(request_to_json(r)), 201
    except MissingSocialMedia as e:
        # Flag so the frontend can offer to link an account and retry.
        return jsonify({"error": str(e), "needs_social_media": True}), 400
    except (KeyError, ValueError) as e:
        return err(e)


@app.post("/api/requests/<request_id>/accept")
@owner_required
@confirmed_required
def api_accept(request_id):
    r, error = _owned_request_or_error(request_id)
    if error:
        return error
    return jsonify(request_to_json(engine.accept_booking(r.id)))


@app.post("/api/requests/<request_id>/reject")
@owner_required
@confirmed_required
def api_reject(request_id):
    r, error = _owned_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    return jsonify(request_to_json(
        engine.reject_booking(r.id, d.get("reason", "El propietario retiró su publicación."))))


@app.post("/api/requests/<request_id>/checkout")
@login_required
@confirmed_required
def api_checkout(request_id):
    """Start paying: returns {"url": <Stripe Checkout URL>, "request": ...}.
    Without Stripe configured the payment is simulated and url is null."""
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    try:
        url, r = engine.start_checkout(r.id)
        return jsonify({"url": url, "request": request_to_json(r)})
    except ValueError as e:  # includes payments.PaymentError
        return err(e)


@app.post("/api/requests/<request_id>/checkout/confirm")
@login_required
@confirmed_required
def api_checkout_confirm(request_id):
    """The renter is back from Stripe: verify the session and lock the date."""
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    try:
        return jsonify(request_to_json(engine.confirm_checkout(r.id, d["session_id"])))
    except StrandedPayment as e:
        # The refund already happened at Stripe, so its record must survive
        # even though this is an error response (after_request would roll
        # it back). Commit here, then tell the renter plainly.
        db_session.commit()
        return jsonify({"error": str(e), "refunded": True,
                        "request": request_to_json(e.request)}), 409
    except (KeyError, ValueError) as e:
        return err(e)


@app.post("/api/requests/<request_id>/cancel")
@login_required
@confirmed_required
def api_cancel(request_id):
    """Cancel a booking. The renter or the suite's owner may do it; who it
    is decides the refund (see payments.refund_for)."""
    try:
        r = engine._get_request(request_id)
    except ValueError as e:
        return err(e, 404)
    me = current_user().id
    if r.renter_id == me:
        by = "renter"
    elif engine._get_box(r.box_id).owner_id == me:
        by = "owner"
    else:
        return jsonify({"error": "That request isn't yours"}), 403
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(request_to_json(engine.cancel_booking(r.id, by, d.get("reason", ""))))
    except ValueError as e:
        return err(e)


@app.post("/api/requests/<request_id>/deposit/claim")
@owner_required
@confirmed_required
def api_claim_deposit(request_id):
    """Owner keeps part of the deposit for damages (after the event)."""
    r, error = _owned_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    evidence = d.get("evidence")
    if isinstance(evidence, str):
        evidence = [line for line in evidence.splitlines()]
    try:
        return jsonify(request_to_json(engine.claim_deposit(
            r.id, float(d["amount"]), d.get("reason", ""), evidence if isinstance(evidence, list) else [])))
    except (KeyError, ValueError) as e:
        return err(e)


@app.post("/api/requests/<request_id>/deposit/claim/respond")
@login_required
@confirmed_required
def api_respond_deposit_claim(request_id):
    """The renter answers a deposit claim; flags it for manual review."""
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    try:
        return jsonify(request_to_json(engine.respond_to_deposit_claim(r.id, d.get("message", ""))))
    except ValueError as e:
        return err(e)


@app.get("/api/cron/run")
def api_cron_run():
    """One runner pass, for Vercel Cron (see vercel.json). Vercel sends
    `Authorization: Bearer <CRON_SECRET>`; anything else is refused, and a
    deployment without CRON_SECRET refuses too rather than run unguarded.
    Hobby plans run crons once a day, which the money rules tolerate: every
    deadline has days of slack, not hours."""
    secret = os.environ.get("CRON_SECRET", "")
    if not secret:
        return jsonify({"error": "CRON_SECRET is not configured"}), 503
    if request.headers.get("Authorization", "") != f"Bearer {secret}":
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify(runner.run_once())


@app.post("/api/stripe/webhook")
def api_stripe_webhook():
    """Stripe → us. Belt and braces for the return-URL confirmation: locks
    the booking even if the renter closed the tab before coming back.
    Needs STRIPE_WEBHOOK_SECRET; unverified payloads are rejected."""
    try:
        event = payments.parse_webhook(request.get_data(), request.headers.get("Stripe-Signature", ""))
    except ValueError as e:
        return err(e, 400)
    if event["type"] in ("charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed"):
        engine.record_dispute(event)
    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        meta = session["metadata"] or {}
        request_id = meta["request_id"] if "request_id" in meta else None
        if request_id:
            try:
                engine.confirm_checkout(request_id, session["id"])
            except StrandedPayment:
                print(f"[palcos] Webhook: payment for request {request_id} refunded (no longer bookable)")
            except ValueError as e:
                # Already confirmed by the return URL: nothing to do, but
                # tell Stripe we got it so it stops retrying.
                print(f"[palcos] Webhook for request {request_id} ignored: {e}")
            ledger.record_unapplied(request_id, session)
    return jsonify({"received": True})


@app.post("/api/requests/<request_id>/payment")
@login_required
@confirmed_required
def api_payment(request_id):
    """Legacy simulated payment (self-reported). Refused once Stripe is
    configured — see api_checkout."""
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    try:
        r = engine.submit_payment(r.id, d.get("provider", "simulated"), d.get("token", "tok_demo"),
                                   float(d["amount"]), float(d["deposit"]))
        return jsonify(request_to_json(r))
    except (KeyError, ValueError) as e:
        return err(e)


@app.get("/api/requests/<request_id>/instructions")
@login_required
def api_instructions(request_id):
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    try:
        text = engine.get_instructions(r.id)
        return jsonify({"instructions": text})
    except ValueError as e:
        return err(e)


@app.post("/api/requests/<request_id>/survey")
@login_required
def api_survey(request_id):
    r, error = _renters_request_or_error(request_id)
    if error:
        return error
    d = request.json or {}
    try:
        survey = engine.post_visit_survey(r.id, int(d["box_experience"]),
                                           int(d["booking_experience"]), d.get("comments", ""))
        return jsonify(survey)
    except (KeyError, ValueError) as e:
        return err(e)


if __name__ == "__main__":
    app.run(debug=True, port=5050)