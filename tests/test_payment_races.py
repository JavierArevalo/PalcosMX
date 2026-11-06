"""Money that arrives when it shouldn't: a Checkout completed for a request
that lost the date, and a balance paid twice. Stripe calls are stubbed so a
session can be 'open' and then 'paid' at the moment the test chooses."""
import uuid

import pytest

import app as palcos
import payments
import runner
from booking_engine import StrandedPayment
from models import RentRequest
from tests.helpers import at, freeze, signup, demo_owner, listing, accepted_request, REQUEST

TODAY = at(2026, 11, 6)


@pytest.fixture
def stripe_like(monkeypatch):
    """Checkout sessions that stay open until the test marks them paid."""
    state = {"paid": set(), "expired": set(), "n": 0}

    def start(rent_request, renter, box, stadium_name, amount, label):
        state["n"] += 1
        sid = f"cs_{uuid.uuid4().hex[:8]}"
        renter.connect_payment_method("stripe", "cus_test")  # what customer_id_for would do
        return {"url": f"https://stripe.test/{sid}", "checkout_session_id": sid,
                "customer_id": "cus_test", "amount": amount}

    def confirm(session_id, rent_request):
        if session_id not in state["paid"]:
            return None
        return {"intent_id": f"pi_{session_id}", "amount": None, "payment_method_id": "pm_x",
                "customer_id": (rent_request.payment or {}).get("customer_id")}

    def expire(session_id):
        if session_id in state["paid"]:
            return "complete"
        state["expired"].add(session_id)
        return "expired"

    monkeypatch.setattr(payments, "start_checkout", start)
    monkeypatch.setattr(payments, "confirm_checkout", confirm)
    monkeypatch.setattr(payments, "expire_checkout", expire)
    monkeypatch.setattr(payments, "is_configured", lambda: True)
    monkeypatch.setattr(payments, "hold_deposit", lambda *a, **k: {"intent_id": f"pi_dep_{uuid.uuid4().hex[:8]}", "status": "authorized"})
    monkeypatch.setattr(payments, "release_deposit", lambda *a, **k: None)
    monkeypatch.setattr(payments, "refund", lambda intent_id, amount, rid, reason: {"refund_id": f"re_{intent_id}", "amount": amount})
    monkeypatch.setattr(payments, "charge_saved_card", lambda *a, **k: {"intent_id": f"pi_off_{uuid.uuid4().hex[:8]}", "status": "succeeded"})
    monkeypatch.setattr(payments, "require_real_payments", lambda: None, raising=False)
    return state


@pytest.fixture
def world(monkeypatch, stripe_like):
    freeze(monkeypatch, TODAY)
    owner, box_id = demo_owner(palcos.app)
    return owner, box_id


def stored(rid):
    palcos.db_session.expire_all()
    return palcos.db_session.get(RentRequest, rid)


def test_renter_superseded_while_on_stripe_is_refunded(world, stripe_like):
    """Only one request per date is accepted at a time: accepting Bob
    supersedes Ana's acceptance. If Ana was already on Stripe's page, her
    session is expired, and if she manages to pay anyway the money comes back."""
    owner, box_id = world
    listing(owner, box_id, "2026-11-10")
    ana, bob = signup(palcos.app, "Ana"), signup(palcos.app, "Bob")
    a = accepted_request(ana, owner, box_id, "2026-11-10")
    sa = ana.post(f"/api/requests/{a}/checkout").get_json()
    assert sa["url"]
    sid_a = stored(a).payment["checkout_session_id"]
    stripe_like["paid"].add(sid_a)  # Ana completes payment at the very moment...

    r = bob.post("/api/requests", json={**REQUEST, "box_id": box_id, "date": "2026-11-10"})
    b = r.get_json()["id"]
    assert owner.post(f"/api/requests/{b}/accept").status_code == 200  # ...the owner supersedes her
    assert stored(a).status == "rejected"
    # the session could not be expired (already complete), so it stays recorded for the refund path
    assert stored(a).payment["checkout_session_id"] == sid_a

    r = ana.post(f"/api/requests/{a}/checkout/confirm", json={"session_id": sid_a})
    assert r.status_code == 409 and r.get_json()["refunded"] is True
    pa = stored(a).payment
    assert pa["refunded_total"] == 1000 and pa["refunds"][0]["kind"] == "stranded_full"
    assert stored(a).status == "rejected" and not pa.get("charges")

    # Bob pays normally
    bob.post(f"/api/requests/{b}/checkout")
    sid_b = stored(b).payment["checkout_session_id"]
    stripe_like["paid"].add(sid_b)
    assert bob.post(f"/api/requests/{b}/checkout/confirm", json={"session_id": sid_b}).get_json()["status"] == "paid"


def test_webhook_refunds_a_stranded_payment_too(world, stripe_like, monkeypatch):
    owner, box_id = world
    listing(owner, box_id, "2026-11-11")
    ana = signup(palcos.app, "Ana")
    a = accepted_request(ana, owner, box_id, "2026-11-11")
    ana.post(f"/api/requests/{a}/checkout")
    sid = stored(a).payment["checkout_session_id"]
    stripe_like["paid"].add(sid)  # paid on Stripe's page...
    owner.post(f"/api/requests/{a}/reject", json={"reason": "Ya no"})  # ...as the owner rejects
    monkeypatch.setattr(payments, "parse_webhook", lambda payload, sig: {
        "type": "checkout.session.completed",
        "data": {"object": {"id": sid, "metadata": {"request_id": a}, "payment_intent": f"pi_{sid}",
                            "payment_status": "paid", "amount_total": 100000}}})
    assert palcos.app.test_client().post("/api/stripe/webhook", data=b"{}").status_code == 200
    assert stored(a).payment["refunded_total"] == 1000


def test_runner_does_not_double_charge_a_balance_the_renter_is_paying(world, stripe_like, monkeypatch):
    owner, box_id = world
    listing(owner, box_id, "2026-12-20")
    ana = signup(palcos.app, "Ana")
    a = accepted_request(ana, owner, box_id, "2026-12-20")
    ana.post(f"/api/requests/{a}/checkout")
    sid = stored(a).payment["checkout_session_id"]
    stripe_like["paid"].add(sid)
    ana.post(f"/api/requests/{a}/checkout/confirm", json={"session_id": sid})
    assert stored(a).status == "reserved"

    # balance due; the renter opens a card checkout for it at the same time
    freeze(monkeypatch, at(2026, 12, 13))
    ana.post(f"/api/requests/{a}/checkout")
    sid2 = stored(a).payment["checkout_session_id"]
    charges = []
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *args, **kw: charges.append(args) or {"intent_id": f"pi_off_{uuid.uuid4().hex[:8]}", "status": "succeeded"})

    # the renter hasn't paid yet: the runner expires the session and charges once
    runner.collect_balances()
    mine = [c for c in charges if c[4] == a]
    assert sid2 in stripe_like["expired"] and len(mine) == 1
    assert stored(a).status == "paid" and stored(a).payment["paid_total"] == 1000
    # the expired session is no longer recorded; a late return-URL hit changes nothing
    palcos.engine.confirm_checkout(a, sid2)
    assert stored(a).payment["paid_total"] == 1000 and len(stored(a).payment["charges"]) == 2


def test_runner_confirms_instead_of_charging_when_the_renter_already_paid(world, stripe_like, monkeypatch):
    owner, box_id = world
    listing(owner, box_id, "2026-12-21")
    ana = signup(palcos.app, "Ana")
    a = accepted_request(ana, owner, box_id, "2026-12-21")
    ana.post(f"/api/requests/{a}/checkout")
    sid = stored(a).payment["checkout_session_id"]
    stripe_like["paid"].add(sid)
    ana.post(f"/api/requests/{a}/checkout/confirm", json={"session_id": sid})
    freeze(monkeypatch, at(2026, 12, 14))
    ana.post(f"/api/requests/{a}/checkout")
    sid2 = stored(a).payment["checkout_session_id"]
    stripe_like["paid"].add(sid2)  # paid on Stripe's page, return URL not hit yet
    charges = []
    monkeypatch.setattr(payments, "charge_saved_card",
                        lambda *args, **kw: charges.append(args) or {"intent_id": f"pi_off_{uuid.uuid4().hex[:8]}", "status": "succeeded"})
    runner.collect_balances()
    assert [c for c in charges if c[4] == a] == []
    p = stored(a)
    assert p.status == "paid" and p.payment["paid_total"] == 1000 and p.payment["balance_status"] == "paid"
