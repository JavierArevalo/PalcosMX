"""Deposit claims need evidence and can be answered; chargebacks are recorded."""
import pytest

import app as palcos
import payments
import runner
from models import RentRequest
from tests.helpers import at, freeze, signup, demo_owner, listing, accepted_request

TODAY = at(2026, 11, 6)


@pytest.fixture
def paid_booking(monkeypatch):
    freeze(monkeypatch, TODAY)
    owner, box_id = demo_owner(palcos.app)
    renter = signup(palcos.app)
    listing(owner, box_id, "2026-11-10", 1000.0)
    rid = accepted_request(renter, owner, box_id, "2026-11-10")
    renter.post(f"/api/requests/{rid}/checkout")
    freeze(monkeypatch, at(2026, 11, 8, 1))
    runner.hold_deposits()
    freeze(monkeypatch, at(2026, 11, 11))
    return owner, renter, rid


def stored(rid):
    palcos.db_session.expire_all()
    return palcos.db_session.get(RentRequest, rid)


def test_claim_requires_evidence(paid_booking):
    owner, renter, rid = paid_booking
    r = owner.post(f"/api/requests/{rid}/deposit/claim", json={"amount": 50, "reason": "Vaso roto"})
    assert r.status_code == 400 and "evidencia" in r.get_json()["error"].lower()
    r = owner.post(f"/api/requests/{rid}/deposit/claim",
                   json={"amount": 50, "reason": "Vaso roto", "evidence": "https://fotos.example/1.jpg\n\n"})
    assert r.status_code == 200
    d = r.get_json()["payment"]["deposit"]
    assert d["claim_evidence"] == ["https://fotos.example/1.jpg"] and d["claim_status"] == "open"
    assert d["respond_by"].startswith("2026-11-14")


def test_renter_can_answer_within_72h_and_it_is_flagged(paid_booking, monkeypatch):
    owner, renter, rid = paid_booking
    owner.post(f"/api/requests/{rid}/deposit/claim",
               json={"amount": 50, "reason": "Vaso roto", "evidence": ["foto"]})
    assert renter.post(f"/api/requests/{rid}/deposit/claim/respond", json={"message": " "}).status_code == 400
    r = renter.post(f"/api/requests/{rid}/deposit/claim/respond", json={"message": "Ya estaba roto"})
    assert r.status_code == 200
    d = r.get_json()["payment"]["deposit"]
    assert d["claim_status"] == "disputed" and d["renter_response"] == "Ya estaba roto"
    assert renter.post(f"/api/requests/{rid}/deposit/claim/respond", json={"message": "otra"}).status_code == 400


def test_response_window_closes(paid_booking, monkeypatch):
    owner, renter, rid = paid_booking
    owner.post(f"/api/requests/{rid}/deposit/claim",
               json={"amount": 50, "reason": "Vaso roto", "evidence": ["foto"]})
    freeze(monkeypatch, at(2026, 11, 15))
    r = renter.post(f"/api/requests/{rid}/deposit/claim/respond", json={"message": "tarde"})
    assert r.status_code == 400 and "venció" in r.get_json()["error"]


def test_chargeback_is_recorded_and_freezes_the_payout(paid_booking, monkeypatch):
    owner, renter, rid = paid_booking
    intent = stored(rid).payment["charges"][0]["intent_id"]
    monkeypatch.setattr(payments, "parse_webhook", lambda payload, sig: {
        "type": "charge.dispute.created",
        "data": {"object": {"id": "dp_1", "payment_intent": intent, "amount": 100000,
                            "reason": "fraudulent", "status": "needs_response"}}})
    assert palcos.app.test_client().post("/api/stripe/webhook", data=b"{}").status_code == 200
    p = stored(rid).payment
    assert p["disputes"][0]["id"] == "dp_1" and p["disputes"][0]["amount"] == 1000
    assert p["payout_status"] == "frozen"
    assert stored(rid).status == "paid"  # a human decides what happens to the booking


def test_unknown_dispute_is_ignored(client, monkeypatch):
    monkeypatch.setattr(payments, "parse_webhook", lambda payload, sig: {
        "type": "charge.dispute.created",
        "data": {"object": {"id": "dp_x", "payment_intent": "pi_nobody", "amount": 100,
                            "reason": "other", "status": "needs_response"}}})
    assert client.post("/api/stripe/webhook", data=b"{}").status_code == 200
